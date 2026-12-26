import AVFoundation
import Core
import CoreMedia
import Speech

/// Nghe tiếng của video bằng bộ nhận diện giọng nói có sẵn trong iPadOS, chạy ngay trên máy.
final class Listener {
    struct Heard { var closed = "", live = "", settled = "" }

    /// Bốn ngôn ngữ của bản thử. Bộ nhận diện không tự đoán được ngôn ngữ, nên muốn tự nhận ra thì cho từng ngôn ngữ nghe thử.
    static let languages = [("en-US", "Anh"), ("ja-JP", "Nhật"), ("zh-CN", "Trung"), ("ko-KR", "Hàn")]

    private let code: String  // rỗng: tự nhận ra tiếng đang nói
    private let lock = NSLock()
    private var converter: AnalyzerInputConverter?
    private var input: AsyncStream<AnalyzerInput>.Continuation?
    private var fed = 0.0, loudest: Float = 0  // số giây tiếng đã đưa vào; âm lượng lớn nhất gần đây
    private var recent: [AVAudioPCMBuffer] = [], held = 0.0, loud = 0.0, still = 1.0  // 6 giây tiếng gần nhất để đoán ngôn ngữ, bỏ chỗ im
    private var sentences = Sentences(), draft = "", last = ContinuousClock.now
    private var task: Task<Void, Never>?

    init(locale: String) { code = locale }

    func start(onHeard: @escaping (Heard) -> Void, onNote: @escaping (String) -> Void) {
        task = Task.detached(priority: .userInitiated) { [self] in
            do { try await run(onHeard, onNote) } catch is CancellationError {} catch { onNote("LỖI nghe: \(error)") }
        }
    }

    func stop() {
        task?.cancel()
        lock.withLock { input?.finish() }
    }

    func take(_ sample: CMSampleBuffer) {
        guard let description = sample.formatDescription, sample.numSamples > 0,
              let buffer = AVAudioPCMBuffer(pcmFormat: AVAudioFormat(cmAudioFormatDescription: description),
                                            frameCapacity: AVAudioFrameCount(sample.numSamples)) else { return }
        buffer.frameLength = buffer.frameCapacity
        guard CMSampleBufferCopyPCMDataIntoAudioBufferList(sample, at: 0, frameCount: Int32(sample.numSamples),
                                                           into: buffer.mutableAudioBufferList) == noErr else { return }
        take(buffer)
    }

    func take(_ buffer: AVAudioPCMBuffer) {
        lock.withLock {
            let seconds = Double(buffer.frameLength) / buffer.format.sampleRate
            var peak: Float = 0
            if let samples = buffer.floatChannelData?[0] {
                for i in stride(from: 0, to: Int(buffer.frameLength) * buffer.stride, by: buffer.stride) { peak = max(peak, abs(samples[i])) }
            }
            loudest = max(loudest, peak)
            still = peak > 0.01 ? 0 : still + seconds
            if code.isEmpty && still < 0.5 {
                (recent, held, loud) = (recent + [buffer], held + seconds, loud + seconds)
                while held > 6 { held -= Self.seconds(recent.removeFirst()) }
            }
            guard let converter, let input, let ready = try? converter.convert(buffer, at: nil) else { return }
            fed += seconds
            ready.forEach { input.yield($0) }
        }
    }

    private static func seconds(_ buffer: AVAudioPCMBuffer) -> Double { Double(buffer.frameLength) / buffer.format.sampleRate }

    private func run(_ onHeard: @escaping (Heard) -> Void, _ onNote: @escaping (String) -> Void) async throws {
        guard code.isEmpty else { return _ = try await listen(code, 0, onHeard, onNote) }
        guard SpeechTranscriber.isAvailable else { throw Trouble("iPad này chưa tự nhận ra tiếng được, hãy chọn sẵn một tiếng.") }
        onNote("đang nghe để nhận ra tiếng…")
        var found: String?, again = 6.0  // again: đưa lại mấy giây tiếng vừa qua cho bộ nghe mới
        while true {
            if let known = found {
                onNote("đã nhận ra: tiếng \(Self.languages.first { $0.0 == known }!.1)")
                (found, again) = (try await listen(known, again, onHeard, onNote), 3)
            } else {
                try await Task.sleep(for: .milliseconds(500))
                let (sound, long) = lock.withLock { (recent, held > 3) }
                if long { found = try await Self.guess(sound) }
            }
        }
    }

    private static func guess(_ sound: [AVAudioPCMBuffer]) async throws -> String? {
        var trials: [Trial] = []
        for (code, _) in languages { trials.append(try await hear(sound, in: code)) }
        return spokenLanguage(trials)
    }

    /// Chờ tới khi video đổi sang tiếng khác, trả về tiếng mới.
    private func change(from code: String) async throws -> String {
        var checked = 0.0
        while true {
            try await Task.sleep(for: .milliseconds(500))
            let (sound, now) = lock.withLock { (recent, loud) }
            guard now - checked > 3 else { continue }
            checked = now
            if try await Self.hear(sound, in: code).score < 0.7, let new = try await Self.guess(sound), new != code { return new }
        }
    }

    /// Nghe bằng một ngôn ngữ, bắt đầu từ `again` giây tiếng vừa qua. Trả về ngôn ngữ mới nếu video đổi tiếng.
    private func listen(_ language: String, _ again: Double, _ onHeard: @escaping (Heard) -> Void, _ onNote: @escaping (String) -> Void) async throws -> String? {
        let locale = Locale(identifier: language)
        let module: any SpeechModule, results: AsyncThrowingStream<(String, Bool, Double), any Error>
        if SpeechTranscriber.isAvailable, let known = await SpeechTranscriber.supportedLocale(equivalentTo: locale) {
            let new = SpeechTranscriber(locale: known, transcriptionOptions: [], reportingOptions: [.volatileResults, .fastResults], attributeOptions: [])
            (module, results) = (new, Self.plain(new.results, \.text))
            onNote("nghe bằng SpeechTranscriber \(known.identifier)")
        } else if let known = await DictationTranscriber.supportedLocale(equivalentTo: locale) {
            let new = DictationTranscriber(locale: known, contentHints: [], transcriptionOptions: [.punctuation],
                                           reportingOptions: [.volatileResults, .frequentFinalization], attributeOptions: [])
            (module, results) = (new, Self.plain(new.results, \.text))
            onNote("nghe bằng DictationTranscriber \(known.identifier)")
        } else {
            throw Trouble("iPad này không nghe được \(locale.identifier).")
        }
        if let request = try await AssetInventory.assetInstallationRequest(supporting: [module]) {
            onNote("đang tải gói nghe của Apple…")
            try await request.downloadAndInstall()
            onNote("đã tải xong gói nghe")
        }
        let analyzer = SpeechAnalyzer(modules: [module])
        let (stream, input) = AsyncStream.makeStream(of: AnalyzerInput.self)
        let converter = try await AnalyzerInputConverter.converter(compatibleWith: [module])
        try await analyzer.start(inputSequence: stream)
        try lock.withLock {
            (self.converter, self.input, sentences, draft, fed) = (converter, input, Sentences(), "", 0)
            var past = recent, extra = held - again
            while extra > 0, !past.isEmpty { extra -= Self.seconds(past.removeFirst()) }
            for buffer in past {
                fed += Self.seconds(buffer)
                try converter.convert(buffer, at: nil).forEach { input.yield($0) }
            }
        }
        onNote("đang nghe")

        let new = try await withThrowingTaskGroup(of: String?.self) { group in
            if code.isEmpty { group.addTask { [self] in try await change(from: language) } }
            group.addTask { [self] in
                for try await (text, final, end) in results {
                    let (heard, delay) = lock.withLock {
                        last = .now
                        draft = final ? "" : text
                        let new = final ? sentences.finish(text, goesOn: true) : sentences.grow(text)
                        return (Heard(closed: new.closed, live: new.live, settled: sentences.settled), fed - end)
                    }
                    onHeard(heard)
                    if final { onNote(String(format: "nghe xong, chậm %.2f giây: %@", delay, text)) }
                }
                return nil
            }
            group.addTask { [self] in
                var reported = ContinuousClock.now
                while true {
                    try await Task.sleep(for: .milliseconds(200))
                    let (quiet, pending, open) = lock.withLock { (ContinuousClock.now - last, !draft.isEmpty, !sentences.isEmpty) }
                    if quiet > .seconds(1.2) {  // người nói đã ngừng: chốt phần đang nói dở, rồi khép câu
                        if pending {
                            lock.withLock { last = .now }
                            try await analyzer.finalize(through: nil)
                        } else if open {
                            let closed = lock.withLock { sentences.finish("", goesOn: false).closed }
                            onHeard(Heard(closed: closed))
                        }
                    }
                    if ContinuousClock.now - reported > .seconds(5) {
                        reported = .now
                        let (seconds, level) = lock.withLock { let l = loudest; loudest = 0; return (fed, l) }
                        onNote(String(format: "đã nhận %.0f giây tiếng, âm lượng lớn nhất %.3f%@", seconds, level, level == 0 ? " (KHÔNG CÓ TIẾNG)" : ""))
                    }
                }
            }
            defer { group.cancelAll() }
            return try await group.next()!
        }
        await analyzer.cancelAndFinishNow()
        return new
    }

    /// Nghe thử một đoạn tiếng bằng một ngôn ngữ. sure: độ tin cậy trung bình 0…1 tính theo số chữ.
    static func hear(_ sound: [AVAudioPCMBuffer], in code: String) async throws -> Trial {
        guard let known = await SpeechTranscriber.supportedLocale(equivalentTo: Locale(identifier: code)) else { return Trial(code: code, text: "", sure: 0) }
        let module = SpeechTranscriber(locale: known, transcriptionOptions: [], reportingOptions: [], attributeOptions: [.transcriptionConfidence])
        if let request = try await AssetInventory.assetInstallationRequest(supporting: [module]) { try await request.downloadAndInstall() }
        let converter = try await AnalyzerInputConverter.converter(compatibleWith: [module])
        let input = try sound.flatMap { try converter.convert($0, at: nil) }
        let analyzer = SpeechAnalyzer(modules: [module])
        let heard = Task {
            var text = "", sum = 0.0
            for try await result in module.results {
                text += String(result.text.characters)
                for run in result.text.runs {
                    sum += (run[AttributeScopes.SpeechAttributes.ConfidenceAttribute.self] ?? 0) * Double(result.text[run.range].characters.count)
                }
            }
            return Trial(code: code, text: text, sure: text.isEmpty ? 0 : sum / Double(text.count))
        }
        _ = try await analyzer.analyzeSequence(AsyncStream { out in
            input.forEach { out.yield($0) }
            out.finish()
        })
        try await analyzer.finalizeAndFinishThroughEndOfInput()
        return try await heard.value
    }

    /// Kết quả của hai bộ nhận diện, đưa về cùng một dạng: (chữ, đã chốt chưa, hết ở giây thứ mấy).
    private static func plain<S: AsyncSequence & Sendable>(_ results: S, _ text: @escaping (S.Element) -> AttributedString)
        -> AsyncThrowingStream<(String, Bool, Double), any Error> where S.Element: SpeechModuleResult {
        AsyncThrowingStream { out in
            let task = Task {
                do {
                    for try await r in results { out.yield((String(text(r).characters), r.isFinal, r.range.end.seconds)) }
                    out.finish()
                } catch { out.finish(throwing: error) }
            }
            out.onTermination = { _ in task.cancel() }
        }
    }
}
