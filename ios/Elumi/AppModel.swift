import Core
import Engine
import SwiftUI
import Translation

private let saved = UserDefaults.standard

@MainActor @Observable
final class AppModel {
    enum Mode: String { case read, listen }
    enum Translator: String { case apple, local }
    struct Caption: Identifiable, Equatable {
        let id: Int
        var original: String
        var translated = ""
    }
    private struct Job {
        let id: Int, text: String, final: Bool, context: [String]
    }

    // Lựa chọn của người dùng, nhớ cho lần sau.
    var mode = Mode(rawValue: saved.string(forKey: "mode") ?? "") ?? .read { didSet { saved.set(mode.rawValue, forKey: "mode") } }
    var engine = Translator(rawValue: saved.string(forKey: "engine") ?? "") ?? .apple { didSet { saved.set(engine.rawValue, forKey: "engine") } }
    var language = saved.string(forKey: "language") ?? "en-US" { didSet { saved.set(language, forKey: "language") } }
    var fontSize = saved.object(forKey: "fontSize") as? Double ?? 34 { didSet { saved.set(fontSize, forKey: "fontSize") } }
    /// Vùng phụ đề, theo tỉ lệ 0…1 của màn hình. Lúc đầu là nửa dưới.
    var area = NSCoder.cgRect(for: saved.string(forKey: "area") ?? "{{0, 0.5}, {1, 0.5}}") {
        didSet {
            saved.set(NSCoder.string(for: area), forKey: "area")
            reader?.use(area)
        }
    }

    private(set) var running = false
    private(set) var status = "Bấm Bắt đầu, rồi đồng ý chia sẻ màn hình."
    private(set) var captions: [Caption] = []
    let journal = Journal()
    @ObservationIgnored private(set) lazy var pip = Pip { [journal] in journal.add($0) }

    @ObservationIgnored private var capture: ScreenCapture?
    @ObservationIgnored private var reader: Reader?
    @ObservationIgnored private var listener: Listener?
    @ObservationIgnored let apple = AppleTranslator()
    @ObservationIgnored let local = LocalTranslator()
    @ObservationIgnored private var waiting: [Job] = []
    @ObservationIgnored private var busy = false
    @ObservationIgnored private var number = 0  // của câu mới nhất
    @ObservationIgnored private var known: [String: String] = [:]
    @ObservationIgnored private var recent: [String] = []

    func start() {
        stop()
        (running, status) = (true, "Đang chờ bạn đồng ý chia sẻ màn hình…")
        let note: (String) -> Void = { text in Task { @MainActor in self.journal.add(text) } }
        if mode == .read {
            let new = Reader(area: area)
            new.start(onText: { text in Task { @MainActor in self.read(text) } }, onNote: note)
            reader = new
        } else {
            let new = Listener(locale: language)
            new.start(onHeard: { heard in Task { @MainActor in self.hear(heard) } }, onNote: { text in
                note(text)
                if ["LỖI", "đang", "đã tải"].contains(where: text.hasPrefix) || text.contains("KHÔNG CÓ TIẾNG") { Task { @MainActor in self.status = text } }
            })
            listener = new
        }
        let (reader, listener) = (self.reader, self.listener)
        capture = ScreenCapture(sound: mode == .listen, onFrame: { reader?.take(Frame(buffer: $0, turned: $1)) },
                                onSound: { listener?.take($0) }, onChange: { going, text in
            Task { @MainActor in
                self.journal.add(text)
                if going { self.status = text } else { self.stop(); self.status = text }
            }
        })
        capture?.start()
        if engine == .local { Task { _ = try? await local.translate("Hello.") } }  // mở model trước câu đầu tiên
        journal.add("bắt đầu: \(mode.rawValue), dịch bằng \(engine.rawValue), vùng \(NSCoder.string(for: area))")
    }

    func stop() {
        capture?.stop()
        reader?.stop()
        listener?.stop()
        (capture, reader, listener) = (nil, nil, nil)
        (running, waiting, captions, recent) = (false, [], [], [])
        status = "Đã dừng."
    }

    /// Ảnh màn hình để chọn vùng phụ đề. Elumi đang che kín màn hình thì lấy ảnh lúc nó còn ở nền.
    func picture(covering: Bool) -> CGImage? { reader?.picture(outside: covering)?.picture }

    // MARK: Chữ đọc được và tiếng nghe được

    private func read(_ text: String) {
        guard running else { return }
        guard !text.isEmpty else {
            (waiting, captions) = ([], [])
            return draw()
        }
        number += 1
        waiting = [Job(id: number, text: text, final: true, context: recent)]  // chỉ câu mới nhất còn đáng dịch
        remember(text)
        pump()
    }

    private func hear(_ heard: Listener.Heard) {
        guard running else { return }
        waiting.removeAll { !$0.final }
        if !heard.closed.isEmpty {
            put(heard.closed)
            waiting.append(Job(id: number, text: heard.closed, final: true, context: recent))
            if waiting.count > 3 { waiting.removeFirst() }  // dịch không kịp thì bỏ câu cũ nhất
            remember(heard.closed)
            number += 1
        }
        if !heard.live.isEmpty {
            put(heard.live)
            if !heard.settled.isEmpty { waiting.append(Job(id: number, text: heard.settled, final: false, context: recent)) }
        }
        draw()
        pump()
    }

    private func put(_ original: String) {
        if let i = captions.firstIndex(where: { $0.id == number }) { captions[i].original = original }
        else { captions = (captions + [Caption(id: number, original: original)]).suffix(4) }
    }

    private func remember(_ text: String) {
        if recent.last != text { recent = (recent + [text]).suffix(3) }
    }

    // MARK: Dịch

    private func pump() {
        guard !busy, !waiting.isEmpty else { return }
        let job = waiting.removeFirst()
        busy = true
        Task {
            let started = ContinuousClock.now
            do {
                let result = try await translate(job)
                journal.add(String(format: "dịch %.0f ms: %@ → %@", (ContinuousClock.now - started) / .milliseconds(1), job.text, result))
                show(job, result)
            } catch {
                journal.add("LỖI dịch: \(error)")
                status = error.localizedDescription
            }
            busy = false
            pump()
        }
    }

    private func translate(_ job: Job) async throws -> String {
        let key = engine.rawValue + cacheKey(job.text)
        if let done = known[key] { return done }
        let context = job.context.filter { $0 != job.text }
        let result = switch engine {
        case .apple: try await apple.translate(job.text, context: context)
        case .local: try await local.translate(job.text).0
        }
        if job.final { known[key] = result }
        return result
    }

    private func show(_ job: Job, _ result: String) {
        guard running else { return }
        if mode == .read {
            // Trong lúc dịch, phụ đề có thể đã biến mất hoặc đã sang câu khác.
            if job.id == number || !waiting.isEmpty { captions = [Caption(id: job.id, original: job.text, translated: result)] }
        } else if let i = captions.firstIndex(where: { $0.id == job.id }) {
            captions[i].translated = result
        }
        draw()
    }

    private func draw() {
        let newest = captions.last(where: { !$0.translated.isEmpty })
        pip.show(top: mode == .listen ? captions.last?.original ?? "" : "", main: newest?.translated ?? "")
    }
}
