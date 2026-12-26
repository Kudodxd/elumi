import Core
import CoreGraphics
import Engine
import Foundation
import UIKit

/// Đọc phụ đề có sẵn trên màn hình. Nhịp đọc theo LiveSession của bản Mac.
final class Reader {
    private let lock = NSLock()
    private var newest: Frame?  // lấy ra là trả ngay, vì hệ thống chỉ có vài khung để dùng xoay vòng
    private var area: CGRect
    private var frames = 0
    private var pictures: (outside: Bitmap?, any: Bitmap?)
    private var task: Task<Void, Never>?

    init(area: CGRect) { self.area = area }

    func take(_ frame: Frame) { lock.withLock { (newest, frames) = (frame, frames + 1) } }
    func use(_ area: CGRect) { lock.withLock { self.area = area } }

    /// Ảnh thu nhỏ để chọn vùng phụ đề: outside là màn hình lúc Elumi không hiện, nếu có.
    func picture(outside: Bool) -> Bitmap? { lock.withLock { outside ? pictures.outside ?? pictures.any : pictures.any } }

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

    /// Elumi có đang ở nền không, có che kín màn hình không, và màn hình đang xoay hướng nào (chỉ đúng khi không ở nền).
    @MainActor private static func window() -> (away: Bool, covering: Bool, turned: CGImagePropertyOrientation) {
        let away = UIApplication.shared.applicationState == .background
        guard let scene = UIApplication.shared.connectedScenes.first as? UIWindowScene else { return (away, false, .up) }
        let covering = !away && scene.effectiveGeometry.coordinateSpace.bounds.width > scene.screen.bounds.width * 0.9
        return switch scene.effectiveGeometry.interfaceOrientation {
        case .landscapeRight: (away, covering, .left)
        case .landscapeLeft: (away, covering, .right)
        case .portraitUpsideDown: (away, covering, .down)
        default: (away, covering, .up)
        }
    }

    private func run(_ ocr: Ocr, _ onText: (String) -> Void, _ onNote: (String) -> Void) async throws {
        let clock = ContinuousClock()
        var tracker = SubtitleTracker(), style = SubtitleStyle()
        var area = CGRect.null, seen: [Int] = [], text = "", sure = false, clear = false, any = false
        var pictured = clock.now - .seconds(60), quiet = clock.now, reported = clock.now, reads = 0, spent = 0.0, described = ""
        var turned = CGImagePropertyOrientation.up, good = clock.now  // good: lần cuối đọc được chữ chắc chắn, hoặc vừa xem lại hướng
        while true {
            try Task.checkCancellation()
            let started = clock.now
            let (frame, wanted) = lock.withLock { defer { newest = nil }; return (newest, self.area) }
            if wanted != area { (area, tracker, style, seen, text, any) = (wanted, .init(), .init(), [], "", false) }
            if var frame {
                any = true
                let app = await MainActor.run { Self.window() }
                if frame.turned == nil {
                    // Elumi đang hiện thì cửa sổ của nó biết hướng. Ở nền thì giữ hướng cuối, và tự xem lại khi lâu không đọc ra chữ.
                    var now = app.away ? turned : app.turned
                    if app.away && started - good > .seconds(4) {
                        good = started
                        frame.turned = turned
                        if let small = frame.bitmap(CGRect(x: 0, y: 0, width: 1, height: 1), step: 3), let more = try ocr.turnsToUpright(small) {
                            now = Frame.turns[(Frame.turns.firstIndex(of: turned)! + more) % 4]
                        }
                    }
                    if now != turned { (turned, tracker, style, seen, text) = (now, .init(), .init(), [], "") }
                    frame.turned = turned
                }
                let what = "\(frame.width)x\(frame.height) \(frame.format) xoay \(frame.turned!.rawValue)"
                if what != described { onNote("khung hình \(what)") }
                described = what
                if started - pictured > .seconds(2), let small = frame.bitmap(CGRect(x: 0, y: 0, width: 1, height: 1), step: 3) {
                    pictured = started
                    lock.withLock { pictures = (app.away ? small : pictures.outside, small) }
                }
                if app.covering {
                    (seen, text) = ([], "")  // cả màn hình là Elumi, không có phụ đề nào để đọc
                } else if let image = frame.bitmap(area) {
                    let now = image.signature
                    if seen.isEmpty || zip(seen, now).contains(where: { abs($0 - $1) > 10 }) {
                        let lines = try ocr.read(image, style: &style)
                        (seen, text) = (now, linesToText(lines))
                        sure = looksComplete(text) && lines.allSatisfy { $0.score >= 0.95 }
                        clear = lines.contains { $0.score >= 0.9 && $0.text.count > 1 && $0.box.x1 - $0.box.x0 > 1.5 * $0.box.height }
                        reads += 1
                        spent += (clock.now - started) / .seconds(1)
                    }
                    if clear { good = started }
                }
            }
            let new = any ? tracker.feed(text, sure: sure) : nil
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
