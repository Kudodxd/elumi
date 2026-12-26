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
    ]

    func run() async {
        note("BẮT ĐẦU")
        await ocr()
        await apple()
        for (gpu, threads) in [(true, 2), (false, 2), (false, 4)] { await local(gpu: gpu, threads: threads) }
        await model.local.unload()
        for (locale, text) in Self.spoken { await speech(locale, text) }
        note("XONG")
    }

    private func note(_ text: String) { model.journal.add("THỬ " + text) }

    private func seconds(_ start: ContinuousClock.Instant) -> Double { (ContinuousClock.now - start) / .seconds(1) }

    /// Vẽ phụ đề lên nửa dưới một màn hình iPad Air 4 (2360×820 điểm) rồi đọc lại.
    private func ocr() async {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        for (_, text) in Self.lines {
            let picture = UIGraphicsImageRenderer(size: CGSize(width: 2360, height: 820), format: format).image { context in
                for x in stride(from: 0, to: 2360, by: 40) {
                    UIColor(hue: CGFloat(x % 700) / 700, saturation: 0.4, brightness: 0.35, alpha: 1).setFill()
                    context.fill(CGRect(x: x, y: 0, width: 40, height: 820))
                }
                let words = NSAttributedString(string: text, attributes: [.font: UIFont.boldSystemFont(ofSize: 72), .foregroundColor: UIColor.white, .strokeColor: UIColor.black, .strokeWidth: -3])
                words.draw(at: CGPoint(x: (2360 - words.size().width) / 2, y: 640))
            }
            guard let image = picture.cgImage, let bitmap = Self.bitmap(image) else { return note("OCR: không vẽ được ảnh") }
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

    private func local(gpu: Bool, threads: Int) async {
        guard FileManager.default.fileExists(atPath: LocalTranslator.file.path) else { return note("Hy-MT3: chưa có file model") }
        let name = "Hy-MT3 \(gpu ? "GPU" : "CPU \(threads) luồng")"
        for (_, text) in Self.lines {
            let start = ContinuousClock.now
            do {
                let (result, speed) = try await model.local.translate(text, context: [], gpu: gpu, threads: threads)
                note(String(format: "%@ %.0f ms (đọc %.0f từ/giây, viết %.1f từ/giây): %@", name, seconds(start) * 1000,
                            Double(speed.promptTokens) / speed.promptSeconds, Double(speed.tokens) / speed.seconds, result))
            } catch { return note("\(name) LỖI \(error)") }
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
