import Core
import CoreGraphics
import Foundation

/// Đọc phụ đề có sẵn trên màn hình. Nhịp đọc theo LiveSession của bản Mac.
final class Reader {
    private let lock = NSLock()
    private var newest: Frame?
    private var area: CGRect
    private var frames = 0
    private var task: Task<Void, Never>?

    init(area: CGRect) { self.area = area }

    func take(_ frame: Frame) { lock.withLock { (newest, frames) = (frame, frames + 1) } }
    func use(_ area: CGRect) { lock.withLock { self.area = area } }

    /// Khung hình gần nhất, để chọn vùng phụ đề.
    var latest: Frame? { lock.withLock { newest } }

    /// onText: câu mới, hoặc rỗng khi phụ đề biến mất. onNote: số đo cho nhật ký.
    func start(onText: @escaping (String) -> Void, onNote: @escaping (String) -> Void) {
        task = Task.detached(priority: .userInitiated) { [self] in
            do {
                let ocr = try Ocr(folder: Bundle.main.resourceURL!)
                try await run(ocr, onText, onNote)
            } catch is CancellationError {
            } catch { onNote("LỖI \(error)") }
        }
    }

    func stop() { task?.cancel() }

    private func run(_ ocr: Ocr, _ onText: (String) -> Void, _ onNote: (String) -> Void) async throws {
        let clock = ContinuousClock()
        var tracker = SubtitleTracker(), style = SubtitleStyle()
        var area = CGRect.null, seen: [Int] = [], text = "", sure = false, last: CVPixelBuffer?
        var quiet = clock.now, reported = clock.now, reads = 0, spent = 0.0, described = ""
        while true {
            try Task.checkCancellation()
            let started = clock.now
            let (frame, wanted) = lock.withLock { (newest, self.area) }
            if wanted != area { (area, tracker, style, seen, text, last) = (wanted, .init(), .init(), [], "", nil) }
            if let frame, frame.buffer !== last {
                last = frame.buffer
                let what = "\(frame.width)x\(frame.height) \(frame.format) xoay \(frame.turned.rawValue)"
                if what != described { onNote("khung hình \(what)") }
                described = what
                if let image = frame.bitmap(area) {
                    let now = image.signature
                    if seen.isEmpty || zip(seen, now).contains(where: { abs($0 - $1) > 10 }) {
                        let lines = try ocr.read(image, style: &style)
                        (seen, text) = (now, linesToText(lines))
                        sure = looksComplete(text) && lines.allSatisfy { $0.score >= 0.95 }
                        reads += 1
                        spent += (clock.now - started) / .seconds(1)
                    }
                }
            }
            let new = last == nil ? nil : tracker.feed(text, sure: sure)
            if let new {
                if !new.isEmpty { style.learn() }
                onText(new)
            }
            if new != nil || tracker.settling { quiet = started }
            if started - reported > .seconds(5) {
                let count = lock.withLock { let n = frames; frames = 0; return n }
                onNote(String(format: "5 giây: %d khung hình, đọc %d lần, mỗi lần %.0f ms", count, reads, reads > 0 ? spent / Double(reads) * 1000 : 0))
                (reported, reads, spent) = (started, 0, 0)
            }
            // Chữ đứng yên đã lâu thì đọc thưa ra cho đỡ nóng máy.
            let still = started - quiet
            let pace: Duration = tracker.settling ? .milliseconds(120) : still > .seconds(10) ? .milliseconds(600)
                : still > .seconds(1.5) ? .milliseconds(400) : .milliseconds(250)
            try await Task.sleep(until: max(started + pace, clock.now + .milliseconds(20)), clock: clock)
        }
    }
}
