import AVFoundation
import Core
import CoreMedia
import Speech

/// Nghe tiếng của video bằng bộ nhận diện giọng nói có sẵn trong iPadOS, chạy ngay trên máy.
final class Listener {
    struct Heard { var closed = "", live = "", settled = "", sure = true }  // sure: chắc đúng tiếng, đáng đem dịch

    /// Bốn ngôn ngữ của bản thử. Bộ nhận diện không tự đoán được ngôn ngữ, nên muốn tự nhận ra thì cho từng ngôn ngữ nghe thử.
    static let languages = [("en-US", "Anh"), ("ja-JP", "Nhật"), ("zh-CN", "Trung"), ("ko-KR", "Hàn")]

    private typealias Time = AttributeScopes.SpeechAttributes.TimeRangeAttribute
    private typealias Confidence = AttributeScopes.SpeechAttributes.ConfidenceAttribute

    private let code: String  // rỗng: tự nhận ra tiếng đang nói
    private let lock = NSLock()
    private var converter: AnalyzerInputConverter?
    private var input: AsyncStream<AnalyzerInput>.Continuation?
    private var fed = 0.0, loudest: Float = 0  // số giây tiếng đã đưa vào; âm lượng lớn nhất gần đây
    private var recent = Recent<AVAudioPCMBuffer>()  // để đoán ngôn ngữ
    private var order = Listener.languages.map(\.0)   // thứ tự nghe thử, tiếng vừa gặp đứng trước
    private var good = 0.0, doubtful = false          // giây cuối cùng còn chắc là đúng tiếng; kết quả mới nhất có đáng ngờ không
    private var sentences = Sentences(), draft = "", last = ContinuousClock.now
    private var safe = (all: Sentences(), draft: ""), held = ""  // chữ ở lần cuối còn chắc đúng tiếng; câu đã khép mà chưa chắc
    private var silent = true                         // chưa hiện chữ nào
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
            if code.isEmpty { recent.add(buffer, seconds: seconds, loud: peak > 0.01) }
            guard let converter, let input, let ready = try? converter.convert(buffer, at: nil) else { return }
            fed += seconds
            ready.forEach { input.yield($0) }
        }
    }

    private static func seconds(_ buffer: AVAudioPCMBuffer) -> Double { Double(buffer.frameLength) / buffer.format.sampleRate }

    private func run(_ onHeard: @escaping (Heard) -> Void, _ onNote: @escaping (String) -> Void) async throws {
        guard code.isEmpty else { return _ = try await listen(code, 0, onHeard, onNote) }
        guard SpeechTranscriber.isAvailable else { throw Trouble("iPad này chưa tự nhận ra tiếng được, hãy chọn sẵn một tiếng.") }
        // Nghe ngay bằng tiếng của lần trước, khỏi chờ đoán xong mới có chữ. Sai tiếng thì change sẽ đổi và nghe lại từ đầu.
        var known = UserDefaults.standard.string(forKey: "heard") ?? order[0], mark = 0.0  // mark: bộ nghe mới nghe lại từ giây này
        while true {
            order = [known] + order.filter { $0 != known }
            guard let new = try await listen(known, mark, onHeard, onNote) else { return }
            (known, mark) = new
        }
    }

    /// Mỗi lần nghe thử phải mở thêm một bộ nghe trong RAM, nên gặp tiếng nào rất rõ thì thôi.
    private func guess(_ sound: [AVAudioPCMBuffer]) async throws -> String? {
        var trials: [Trial] = []
        for code in order {
            trials.append(try await Self.hear(sound, in: code).trial)
            if trials.last!.score >= 0.8 { return code }
        }
        return spokenLanguage(trials)
    }

    /// Chờ tới khi video đổi sang tiếng khác, trả về tiếng mới và giây mà nó bắt đầu.
    private func change(from code: String, _ mark: Double) async throws -> (String, Double) {
        var checked = lock.withLock { recent.heard }
        while true {
            try await Task.sleep(for: .milliseconds(500))
            let (now, good, patience, unsure) = lock.withLock { (recent.heard, self.good, doubtful ? 2.5 : 4, recent.since(self.good)) }
            guard now - max(good, checked) > patience else { continue }
            checked = now
            let new = try await guess(unsure.sounds)
            if let new, new != code {
                // Mốc good chỉ gần đúng, có khi đã lấn vài giây sang tiếng mới, nên tìm chỗ bắt đầu từ trước đó 4 giây.
                let wide = lock.withLock { recent.since(max(mark, good - 4)) }
                return (new, try await Self.hear(wide.sounds, in: new).start.map { wide.start + $0 - 0.4 } ?? good)
            }
            lock.withLock {
                doubtful = false
                if new != nil { self.good = max(self.good, now) }
            }
        }
    }

    /// Nghe bằng một ngôn ngữ, bắt đầu từ giây `mark`. Trả về kết quả của change nếu video đổi tiếng.
    private func listen(_ language: String, _ mark: Double, _ onHeard: @escaping (Heard) -> Void, _ onNote: @escaping (String) -> Void) async throws -> (String, Double)? {
        let locale = Locale(identifier: language)
        let module: any SpeechModule, results: AsyncThrowingStream<(AttributedString, Bool, Double), any Error>
        if SpeechTranscriber.isAvailable, let known = await SpeechTranscriber.supportedLocale(equivalentTo: locale) {
            let new = SpeechTranscriber(locale: known, transcriptionOptions: [], reportingOptions: [.volatileResults, .fastResults],
                                        attributeOptions: code.isEmpty ? [.transcriptionConfidence, .audioTimeRange] : [])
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
            (good, doubtful, safe, held) = (mark, false, (sentences, ""), "")
            for buffer in recent.since(mark).sounds {
                fed += Self.seconds(buffer)
                try converter.convert(buffer, at: nil).forEach { input.yield($0) }
            }
        }
        onNote("đang nghe")

        let new = try await withThrowingTaskGroup(of: (String, Double)?.self) { group in
            if code.isEmpty { group.addTask { [self] in try await change(from: language, mark) } }
            group.addTask { [self] in
                var named = !code.isEmpty
                for try await (rich, final, end) in results {
                    let said = String(rich.characters), score = code.isEmpty ? Self.score(rich, end, final, in: language) : nil
                    let text = final && isStray(said) ? "" : said  // có khi chỉ chốt ra ",...."
                    let (heard, delay, proof, first, sound) = lock.withLock {
                        last = .now
                        // Kết quả chưa chốt luôn ghi là hết ở giây mới nhất, dù chữ mới tới đoạn trước đó: lùi lại 2 giây,
                        // và chữ không dài thêm thì không tính.
                        let proof = final ? (score ?? 0) >= 0.7 : (score ?? 0) >= 0.9 && text != draft
                        // Đo trên video thật: câu tiếng Anh thật nhưng ngắn chỉ được 0,44–0,68, câu chép bừa tiếng khác 0–0,38.
                        if let score { doubtful = score < (final ? 0.42 : 0.7) }
                        if proof { good = max(good, recent.heard - (final ? max(0, fed - end) : 2)) }
                        draft = final ? "" : text
                        let new = final ? sentences.finish(text, goesOn: true) : sentences.grow(text), closed = close(new.closed)
                        if proof { safe = (sentences, draft) }
                        // Từ đầu tới giờ chưa lúc nào đúng tiếng thì khoan hiện, vì sắp đổi tiếng rồi nghe lại.
                        let live = doubtful && good == mark ? "" : new.live, first = silent && !live.isEmpty
                        if first { silent = false }
                        return (Heard(closed: closed, live: live, settled: sentences.settled, sure: !doubtful), fed - end, proof, first,
                                code.isEmpty ? recent.heard : fed)
                    }
                    if first { onNote(String(format: "hiện chữ đầu tiên, sau %.1f giây có tiếng", sound)) }
                    if proof && !named {
                        named = true
                        UserDefaults.standard.set(language, forKey: "heard")
                        onNote(String(format: "đã nhận ra: tiếng %@, sau %.1f giây có tiếng", Self.languages.first { $0.0 == language }!.1, sound))
                    }
                    if !heard.closed.isEmpty || !heard.live.isEmpty { onHeard(heard) }
                    if final { onNote(String(format: "nghe xong, chậm %.2f giây, tin %.2f: %@", delay, score ?? 1, said)) }
                }
                return nil
            }
            group.addTask { [self] in
                var reported = ContinuousClock.now
                while true {
                    try await Task.sleep(for: .milliseconds(200))
                    let (quiet, pending, open, closed) = lock.withLock {
                        let quiet = ContinuousClock.now - last
                        if quiet > .seconds(4) { doubtful = false }  // im lâu thì thôi chờ xem có đổi tiếng không
                        return (quiet, !draft.isEmpty, !sentences.isEmpty, close(""))
                    }
                    if !closed.isEmpty { onHeard(Heard(closed: closed)) }
                    if quiet > .seconds(1.2) {  // người nói đã ngừng: chốt phần đang nói dở, rồi khép câu
                        if pending {
                            lock.withLock { last = .now }
                            try await analyzer.finalize(through: nil)
                        } else if open {
                            let closed = lock.withLock { close(sentences.finish("", goesOn: false).closed) }
                            if !closed.isEmpty { onHeard(Heard(closed: closed)) }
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
        // Câu còn dở của tiếng cũ, tới chỗ còn chắc đúng tiếng.
        let rest = lock.withLock { ownPart(safe.all.finish(safe.draft, goesOn: false).closed, of: language) }
        if !rest.isEmpty { onHeard(Heard(closed: rest)) }
        await analyzer.cancelAndFinishNow()
        return new
    }

    /// Câu vừa khép. Chưa chắc đúng tiếng thì giữ lại, đợi change xem video có đổi tiếng không. Gọi khi đang giữ khoá.
    private func close(_ sentence: String) -> String {
        held = joinText([held, sentence])
        guard !doubtful, !held.isEmpty else { return "" }
        defer { (held, safe) = ("", (sentences, draft)) }
        return held
    }

    /// Khúc cuối của kết quả có đúng là tiếng đó không, 0…1. Kết quả chưa chốt không kèm độ tin cậy, nên chỉ xem được có đúng
    /// loại chữ không; với tiếng Anh thì không biết gì (nil), vì nghe bừa cũng ra chữ Latinh.
    private static func score(_ text: AttributedString, _ end: Double, _ final: Bool, in code: String) -> Double? {
        if final { return trial(text, in: code, from: end - 3).score }
        let last = String(text.characters.suffix(20))
        return code.hasPrefix("en") || last.isEmpty ? nil : Trial(code: code, text: last, sure: 1).score
    }

    /// Phần chữ nói sau giây start. sure: độ tin cậy trung bình 0…1 tính theo số chữ.
    private static func trial(_ text: AttributedString, in code: String, from start: Double = 0) -> Trial {
        var plain = "", sum = 0.0
        for run in text.runs {
            if let time = run[Time.self], time.end.seconds <= start { continue }
            let part = String(text[run.range].characters)
            plain += part
            sum += (run[Confidence.self] ?? 0) * Double(part.count)
        }
        return Trial(code: code, text: plain, sure: plain.isEmpty ? 0 : sum / Double(plain.count))
    }

    /// Nghe thử một đoạn tiếng bằng một ngôn ngữ, và tìm giây mà ngôn ngữ đó bắt đầu trong đoạn.
    static func hear(_ sound: [AVAudioPCMBuffer], in code: String) async throws -> (trial: Trial, start: Double?) {
        guard let known = await SpeechTranscriber.supportedLocale(equivalentTo: Locale(identifier: code)) else { return (Trial(code: code, text: "", sure: 0), nil) }
        let module = SpeechTranscriber(locale: known, transcriptionOptions: [], reportingOptions: [], attributeOptions: [.transcriptionConfidence, .audioTimeRange])
        if let request = try await AssetInventory.assetInstallationRequest(supporting: [module]) { try await request.downloadAndInstall() }
        let converter = try await AnalyzerInputConverter.converter(compatibleWith: [module])
        let input = try sound.flatMap { try converter.convert($0, at: nil) }
        let analyzer = SpeechAnalyzer(modules: [module])
        let heard = Task {
            var text = AttributedString()
            for try await result in module.results { text += result.text }
            let words = text.runs.map { (String(text[$0.range].characters), $0[Confidence.self] ?? 0, $0[Time.self]?.start.seconds ?? 0, $0[Time.self]?.end.seconds ?? 0) }
            // Đầu đoạn còn dính tiếng cũ thì chỉ chấm từ chỗ tiếng này bắt đầu, miễn là đủ dài để tin.
            let start = spokenStart(words, of: code), enough = sound.reduce(0) { $0 + seconds($1) } - (start ?? 0) > 1.5
            return (trial(text, in: code, from: enough ? start ?? 0 : 0), start)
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
        -> AsyncThrowingStream<(AttributedString, Bool, Double), any Error> where S.Element: SpeechModuleResult {
        AsyncThrowingStream { out in
            let task = Task {
                do {
                    for try await r in results { out.yield((text(r), r.isFinal, r.range.end.seconds)) }
                    out.finish()
                } catch { out.finish(throwing: error) }
            }
            out.onTermination = { _ in task.cancel() }
        }
    }
}
