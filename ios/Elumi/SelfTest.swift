import AVFoundation
import Core
import Engine
import Speech
import SwiftUI

/// Đo từng phần ngay trên iPad mà không cần ghi màn hình. Chạy bằng nút “Đo thử” hoặc tham số `do-thu`.
/// Kết quả nằm trong nhật ký; so chữ với bản Mac bằng mắt.
@MainActor
struct SelfTest {
    let model: AppModel

    private static let lines = [
        ("en", "We should leave right now."), ("ja", "今日は天気がいいですね。一緒に散歩に行きませんか？"),
        ("zh-Hans", "我们明天早上八点出发，请不要迟到。"), ("ko", "이 책을 어디에서 샀어요?"),
    ]
    private static let spoken = [
        ("en-US", "Good morning everyone. Today we are going to talk about the history of the city. It was founded more than two hundred years ago."),
        ("ja-JP", "おはようございます。今日は町の歴史についてお話しします。この町は二百年以上前に作られました。"),
        ("zh-CN", "大家早上好。今天我们来谈谈这座城市的历史。它是在两百多年前建立的，当时这里只有几户人家。"),
        ("ko-KR", "여러분 안녕하세요. 오늘은 이 도시의 역사에 대해 이야기하겠습니다. 이 도시는 이백 년도 더 전에 세워졌습니다."),
    ]

    func run() async {
        note("BẮT ĐẦU")
        await ocr()
        await apple()
        await local()
        await model.local.unload()
        for (locale, text) in Self.spoken { await speech(locale, text) }
        note("XONG")
    }

    /// Đo Hy-MT3 lúc Elumi ở nền, khi hệ thống chia cho ít nhân CPU hơn. Tham số `do-nen`, rồi mở app khác đè lên.
    func background() async {
        note("BẮT ĐẦU đo ở nền")
        let engine = AVAudioEngine(), player = AVAudioPlayerNode()
        do {  // phát tiếng im lặng để hệ thống không treo app
            try AVAudioSession.sharedInstance().setCategory(.playback, options: .mixWithOthers)
            try AVAudioSession.sharedInstance().setActive(true)
            engine.attach(player)
            engine.connect(player, to: engine.mainMixerNode, format: nil)
            let quiet = AVAudioPCMBuffer(pcmFormat: player.outputFormat(forBus: 0), frameCapacity: 44100)!
            quiet.frameLength = quiet.frameCapacity
            try engine.start()
            player.scheduleBuffer(quiet, at: nil, options: .loops, completionHandler: nil)
            player.play()
        } catch { return note("âm thanh LỖI \(error)") }
        while UIApplication.shared.applicationState != .background { try? await Task.sleep(for: .milliseconds(500)) }
        try? await Task.sleep(for: .seconds(3))
        let picture = Self.subtitle(Self.lines[1].1)!, texts = Self.lines.map(\.1)
        for (threads, mapped, urgent) in [(4, true, false), (4, false, false), (4, false, true), (3, false, true), (2, false, true), (2, false, false), (4, true, true)] {
            let before = cpuSeconds(), pages = pagesRead(), start = ContinuousClock.now
            let result = await Task.detached(priority: .userInitiated) { () -> String in
                let reader = Task.detached(priority: .userInitiated) { () -> String in
                    guard let ocr = try? Ocr(folder: Bundle.main.resourceURL!) else { return "không" }
                    var count = 0, spent = 0.0
                    while !Task.isCancelled {
                        let start = ContinuousClock.now
                        var style = SubtitleStyle()
                        _ = try? ocr.read(picture, style: &style)
                        (count, spent) = (count + 1, spent + (ContinuousClock.now - start) / .milliseconds(1))
                        try? await Task.sleep(until: start + .milliseconds(250))
                    }
                    return String(format: "%d lần, mỗi lần %.0f ms", count, spent / Double(max(1, count)))
                }
                var times: [String] = []
                do {
                    let model = try LocalModel(path: LocalTranslator.file.path, threads: threads, mapped: mapped, urgent: urgent)
                    for text in ["Hello."] + texts {  // câu đầu chỉ để mở model
                        let start = ContinuousClock.now
                        let done = try model.translate(text, stop: { ContinuousClock.now - start > .seconds(15) })
                        times.append(String(format: "%.0f", (ContinuousClock.now - start) / .milliseconds(1)) + (done == nil ? " (chưa xong)" : ""))
                        if done == nil { break }
                    }
                } catch { times.append("LỖI \(error)") }
                reader.cancel()
                return times.joined(separator: " ") + " ms; đọc chữ " + (await reader.value)
            }.value
            note(String(format: "%d luồng%@%@: %@; CPU %.0f%%, đọc lại %d trang nhớ từ đĩa", threads, mapped ? ", ánh xạ file" : ", chép vào RAM", urgent ? ", ưu tiên cao" : "",
                        result, (cpuSeconds() - before) / seconds(start) * 100, pagesRead() - pages))
        }
        player.stop()
        note("XONG")
    }

    /// Nghe thử mỗi giọng lần lượt bằng cả bốn ngôn ngữ, xem độ tin cậy có chỉ ra đúng ngôn ngữ không. Tham số `do-tieng`.
    func languages() async {
        note("BẮT ĐẦU đoán ngôn ngữ")
        for (voice, text) in Self.spoken {
            let sounds = await Self.speak(text, voice)
            for length in [3.0, 6.0] {
                var part: [AVAudioPCMBuffer] = [], total = 0.0
                for sound in sounds where total < length {
                    part.append(sound)
                    total += Double(sound.frameLength) / sound.format.sampleRate
                }
                for (code, _) in Listener.languages { await tryHearing(part, code, "giọng \(voice) \(Int(length)) giây") }
            }
        }
        // iPad không cho bốn bộ nghe cùng lúc: xem một bộ đang nghe thật thì còn nghe thử thêm được mấy bộ.
        let live = Listener(locale: "en-US"), sounds = await Self.speak(Self.spoken[1].1, "ja-JP")
        live.start(onHeard: { _ in }, onNote: { _ in })
        try? await Task.sleep(for: .seconds(3))
        await tryHearing(sounds, "ja-JP", "đang có 1 bộ, thêm 1")
        async let one: Void = tryHearing(sounds, "ja-JP", "đang có 1 bộ, thêm 2")
        async let two: Void = tryHearing(sounds, "zh-CN", "đang có 1 bộ, thêm 2")
        _ = await (one, two)
        live.stop()
        note("XONG")
    }

    private func tryHearing(_ sound: [AVAudioPCMBuffer], _ code: String, _ what: String) async {
        let start = ContinuousClock.now
        do {
            let (text, sure) = try await Listener.hear(sound, in: code)
            note(String(format: "%@, nghe bằng %@: tin %.2f, %.0f ms: %@", what, code, sure, seconds(start) * 1000, text))
        } catch { note("\(what), nghe bằng \(code): LỖI \(error)") }
    }

    private func note(_ text: String) { model.journal.add("THỬ " + text) }

    /// Số lần phải lấy một trang nhớ từ đĩa vì hệ thống đã bỏ nó khỏi RAM.
    private func pagesRead() -> Int {
        var u = rusage()
        getrusage(RUSAGE_SELF, &u)
        return u.ru_majflt
    }

    private func seconds(_ start: ContinuousClock.Instant) -> Double { (ContinuousClock.now - start) / .seconds(1) }

    /// Phụ đề vẽ lên nửa dưới một màn hình iPad Air 4 (2360×820 điểm).
    private static func subtitle(_ text: String) -> Bitmap? {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let picture = UIGraphicsImageRenderer(size: CGSize(width: 2360, height: 820), format: format).image { context in
            for x in stride(from: 0, to: 2360, by: 40) {
                UIColor(hue: CGFloat(x % 700) / 700, saturation: 0.4, brightness: 0.35, alpha: 1).setFill()
                context.fill(CGRect(x: x, y: 0, width: 40, height: 820))
            }
            let words = NSAttributedString(string: text, attributes: [.font: UIFont.boldSystemFont(ofSize: 72), .foregroundColor: UIColor.white, .strokeColor: UIColor.black, .strokeWidth: -3])
            words.draw(at: CGPoint(x: (2360 - words.size().width) / 2, y: 640))
        }
        return picture.cgImage.flatMap(bitmap)
    }

    private func ocr() async {
        for (_, text) in Self.lines {
            guard let bitmap = Self.subtitle(text) else { return note("OCR: không vẽ được ảnh") }
            let result = await Task.detached { () -> String in
                do {
                    let clock = ContinuousClock(), opened = clock.now
                    let ocr = try Ocr(folder: Bundle.main.resourceURL!)
                    let ready = clock.now
                    var found = "", times: [Double] = []
                    for _ in 0..<5 {
                        let start = clock.now
                        var style = SubtitleStyle()
                        found = linesToText(try ocr.read(bitmap, style: &style))
                        times.append((clock.now - start) / .milliseconds(1))
                    }
                    return String(format: "mở %.0f ms, đọc %@ ms: %@", (ready - opened) / .milliseconds(1), times.map { String(Int($0)) }.joined(separator: " "), found)
                } catch { return "LỖI \(error)" }
            }.value
            note("OCR \(result)")
        }
    }

    private static func bitmap(_ image: CGImage) -> Bitmap? {
        let (w, h) = (image.width, image.height)
        var pixels = [UInt8](repeating: 0, count: w * h * 4)
        guard let context = CGContext(data: &pixels, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                      bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue) else { return nil }
        context.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
        var out = [UInt8](repeating: 0, count: w * h * 3)
        for i in 0..<(w * h) { for c in 0..<3 { out[i * 3 + c] = pixels[i * 4 + c] } }
        return Bitmap(width: w, height: h, data: out)
    }

    private func apple() async {
        for (code, text) in Self.lines {
            let status = await AppleTranslator.status(code)
            guard status == .installed else { note("Apple \(code): gói dịch \(status)"); continue }
            for turn in 1...2 {
                let start = ContinuousClock.now
                do {
                    let result = try await model.apple.translate(text, context: [])
                    note(String(format: "Apple lần %d, %.0f ms: %@", turn, seconds(start) * 1000, result))
                } catch { note("Apple LỖI \(error)") }
            }
        }
    }

    private func local() async {
        guard FileManager.default.fileExists(atPath: LocalTranslator.file.path) else { return note("Hy-MT3: chưa có file model") }
        for (_, text) in Self.lines + Self.lines {
            let start = ContinuousClock.now
            do {
                let result = try await model.local.translate(text)!, speed = await model.local.speed!
                note(String(format: "Hy-MT3 %.0f ms (đọc %d từ trong %.0f ms, viết %.1f từ/giây): %@", seconds(start) * 1000,
                            speed.promptTokens, speed.promptSeconds * 1000, Double(speed.tokens) / speed.seconds, result))
            } catch { return note("Hy-MT3 LỖI \(error)") }
        }
    }

    /// Cho giọng đọc của iPadOS đọc thành tiếng (không phát ra loa), đưa vào phần nghe theo đúng tốc độ thật.
    private func speech(_ locale: String, _ text: String) async {
        let known = await SpeechTranscriber.supportedLocale(equivalentTo: Locale(identifier: locale))
        note("nghe \(locale): SpeechTranscriber \(SpeechTranscriber.isAvailable ? "có" : "KHÔNG"), ngôn ngữ \(known?.identifier ?? "không có")")
        let sounds = await Self.speak(text, locale)
        guard !sounds.isEmpty else { return note("nghe \(locale): không có giọng đọc") }
        let listener = Listener(locale: locale), started = ContinuousClock.now
        let (ready, isReady) = AsyncStream.makeStream(of: Bool.self)
        listener.start(onHeard: { heard in
            Task { @MainActor in
                if !heard.closed.isEmpty { note(String(format: "nghe %.1f giây, câu xong: %@", seconds(started), heard.closed)) }
            }
        }, onNote: { text in
            Task { @MainActor in note(text) }
            if text == "đang nghe" || text.hasPrefix("LỖI") { isReady.yield(text == "đang nghe") }
        })
        for await fine in ready {
            guard fine else { return }
            break
        }
        for sound in sounds {
            listener.take(sound)
            try? await Task.sleep(for: .seconds(Double(sound.frameLength) / sound.format.sampleRate))
        }
        // Tiếng im lặng nối sau, như lúc người nói đã ngừng.
        if let quiet = AVAudioPCMBuffer(pcmFormat: sounds[0].format, frameCapacity: AVAudioFrameCount(sounds[0].format.sampleRate / 10)) {
            quiet.frameLength = quiet.frameCapacity
            for _ in 0..<40 {
                listener.take(quiet)
                try? await Task.sleep(for: .milliseconds(100))
            }
        }
        listener.stop()
    }

    private static func speak(_ text: String, _ locale: String) async -> [AVAudioPCMBuffer] {
        guard let voice = AVSpeechSynthesisVoice(language: locale) else { return [] }
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = voice
        let synthesizer = AVSpeechSynthesizer()
        let (stream, out) = AsyncStream.makeStream(of: AVAudioPCMBuffer.self)
        synthesizer.write(utterance) { @Sendable buffer in
            guard let sound = buffer as? AVAudioPCMBuffer, sound.frameLength > 0 else { return out.finish() }
            out.yield(sound)
        }
        var sounds: [AVAudioPCMBuffer] = []
        for await sound in stream { sounds.append(sound) }
        withExtendedLifetime(synthesizer) {}
        return sounds
    }
}
