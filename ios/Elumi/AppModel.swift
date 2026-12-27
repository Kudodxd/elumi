import Core
import Engine
import SwiftUI

private let saved = UserDefaults.standard

@MainActor @Observable
final class AppModel {
    enum Mode: String { case read, listen }
    /// Hiện gì khi nghe tiếng. Khi đọc phụ đề thì lời gốc đã có trong video.
    enum Show: String { case both, translation, original }

    struct Sentence: Identifiable, Equatable {
        let id: Int
        let time = Date.now
        var original: String
        var translated = ""
    }
    private struct Job {
        let id: Int, text: String, final: Bool
        var settled = ""  // phần đầu đã chắc của câu đang nói dở
    }

    // Lựa chọn của người dùng, nhớ cho lần sau.
    var mode = Mode(rawValue: saved.string(forKey: "mode") ?? "") ?? .read { didSet { saved.set(mode.rawValue, forKey: "mode") } }
    var engine = Translator(rawValue: saved.string(forKey: "engine") ?? "")
        ?? (FileManager.default.fileExists(atPath: LocalTranslator.file.path) ? .local : .apple) {
        didSet {
            saved.set(engine.rawValue, forKey: "engine")
            if engine != .local { Task { await local.unload() } }  // trả RAM lại cho video
        }
    }
    var language = saved.string(forKey: "language") ?? "" { didSet { saved.set(language, forKey: "language") } }
    var show = Show(rawValue: saved.string(forKey: "show") ?? "") ?? .both { didSet { saved.set(show.rawValue, forKey: "show") } }
    var look = saved.data(forKey: "look").flatMap { try? JSONDecoder().decode(Look.self, from: $0) } ?? Look() {
        didSet {
            saved.set(try? JSONEncoder().encode(look), forKey: "look")
            pip.look = look
        }
    }
    /// Bảng tên, mỗi dòng một tên: “白月 = Bạch Nguyệt”. Chỉ Hy-MT3 dùng được, như bản Mac.
    var names = saved.string(forKey: "names") ?? "" {
        didSet {
            saved.set(names, forKey: "names")
            known = [:]
        }
    }
    /// Vùng phụ đề, theo tỉ lệ 0…1 của màn hình. nil là tự tìm phụ đề trong video.
    var area = saved.string(forKey: "area").map(NSCoder.cgRect) {
        didSet {
            saved.set(area.map(NSCoder.string), forKey: "area")
            reader?.use(area)
        }
    }

    private(set) var running = false
    private(set) var paused = false
    private(set) var status = "Bấm Bắt đầu, rồi đồng ý chia sẻ màn hình."
    private(set) var captions: [Sentence] = []  // đang hiện
    private(set) var past: [Sentence] = []      // các câu đã qua, chỉ nằm trong bộ nhớ
    let journal = Journal()
    @ObservationIgnored private(set) lazy var pip = Pip(look: look) { [journal] in journal.add($0) }

    @ObservationIgnored private var capture: ScreenCapture?
    @ObservationIgnored private var reader: Reader?
    @ObservationIgnored private var listener: Listener?
    @ObservationIgnored let apple = AppleTranslator()
    @ObservationIgnored let local = LocalTranslator()
    @ObservationIgnored private let online = Online()
    @ObservationIgnored private let closed = Flag()  // đang tạm dừng: bỏ hình và tiếng
    @ObservationIgnored private let rush = Flag()    // có câu vừa nói xong: bỏ lần dịch câu đang nói dở
    @ObservationIgnored private var waiting: [Job] = []
    @ObservationIgnored private var busy = false
    @ObservationIgnored private var number = 0  // của câu mới nhất
    @ObservationIgnored private var first = 0   // của câu đầu tiên trong lần chạy này
    @ObservationIgnored private var gone = false           // phụ đề gốc đã tắt
    @ObservationIgnored private var shownAt = ContinuousClock.now
    @ObservationIgnored private var hiding: Task<Void, Never>?
    @ObservationIgnored private var load: Task<Void, Never>?
    @ObservationIgnored private var growing = Growing()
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
                if ["LỖI", "đang", "đã tải", "đã nhận ra"].contains(where: text.hasPrefix) || text.contains("KHÔNG CÓ TIẾNG") { Task { @MainActor in self.status = text } }
            })
            listener = new
        }
        let (reader, listener, closed) = (self.reader, self.listener, self.closed)
        capture = ScreenCapture(sound: mode == .listen, onFrame: { if !closed.on { reader?.take(Frame(buffer: $0, turned: $1)) } },
                                onSound: { if !closed.on { listener?.take($0) } }, onChange: { going, text in
            Task { @MainActor in
                self.journal.add(text)
                if going {
                    self.status = text
                    self.pip.show(top: "", main: self.mode == .read ? "Đang chờ phụ đề…" : "Đang nghe…")
                } else { self.stop(); self.status = text }
            }
        })
        capture?.start()
        if engine == .local { Task { _ = try? await local.translate("Hello.") } }  // mở model trước câu đầu tiên
        load = Task { await noteLoad() }
        journal.add("bắt đầu: \(mode.rawValue), dịch bằng \(engine.rawValue), vùng \(area.map(NSCoder.string) ?? "tự tìm")")
    }

    func stop() {
        capture?.stop()
        reader?.stop()
        listener?.stop()
        (capture, reader, listener) = (nil, nil, nil)
        (running, waiting, captions, recent) = (false, [], [], [])
        (paused, closed.on) = (false, false)
        number += 1
        first = number  // bản dịch của lần chạy trước về muộn thì bỏ
        hiding?.cancel()
        load?.cancel()
        status = "Đã dừng."
        pip.show(top: "", main: "Elumi đang dừng")
    }

    /// Mỗi 20 giây ghi mức dùng máy vào nhật ký: hệ thống có thể tắt app ở nền nếu dùng CPU quá nhiều.
    private func noteLoad() async {
        var before = cpuSeconds(), pages = pagesRead()
        while (try? await Task.sleep(for: .seconds(20))) != nil {
            let (now, read) = (cpuSeconds(), pagesRead())
            journal.add(String(format: "CPU %.0f%% của một nhân, đọc lại %d trang nhớ từ đĩa", (now - before) / 20 * 100, read - pages))
            (before, pages) = (now, read)
        }
    }

    /// Ngừng đọc và nghe mà không phải xin chia sẻ màn hình lại.
    func pause(_ on: Bool) {
        guard running else { return }
        (paused, closed.on) = (on, on)
        (waiting, captions) = ([], [])
        status = on ? "Đang tạm dừng." : "Đang ghi màn hình"
        if on { pip.show(top: "", main: "Đang tạm dừng") } else { draw() }
    }

    /// Ảnh màn hình để chọn vùng. Elumi đang che kín màn hình thì lấy ảnh lúc nó còn ở nền.
    func picture(covering: Bool) -> Bitmap? { reader?.picture(outside: covering) }

    // MARK: Chữ đọc được và tiếng nghe được

    private func read(_ text: String) {
        guard running, !paused else { return }
        gone = text.isEmpty
        guard !gone else {  // giữ bản dịch thêm cho đủ thời gian đọc rồi mới xoá
            return hide(after: max(.zero, readingTime(captions.last?.translated ?? "") - (ContinuousClock.now - shownAt)))
        }
        if past.last?.original != text {
            number += 1
            keep(text)
        }
        waiting = [Job(id: number, text: text, final: true)]  // chỉ câu mới nhất còn đáng dịch
        pump()
    }

    private func hear(_ heard: Listener.Heard) {
        guard running, !paused else { return }
        waiting.removeAll { !$0.final }
        if heard.live.isEmpty { hide(after: readingTime(heard.closed) + .seconds(2)) } else { hiding?.cancel() }
        if !heard.closed.isEmpty {
            put(heard.closed)
            keep(heard.closed)
            waiting.append(Job(id: number, text: heard.closed, final: true))
            if waiting.count > 3 { waiting.removeFirst() }  // dịch không kịp thì bỏ câu cũ nhất
            rush.on = true
            number += 1
        }
        if !heard.live.isEmpty {
            put(heard.live)
            // Chỉ Hy-MT3 viết tiếp được bản dịch dở; bộ dịch khác chờ phần đã chắc.
            let text = engine == .local ? heard.live : heard.settled
            if !text.isEmpty && heard.sure { waiting.append(Job(id: number, text: text, final: false, settled: heard.settled)) }
        }
        draw()
        pump()
    }

    private func put(_ original: String) {
        if let i = captions.firstIndex(where: { $0.id == number }) { captions[i].original = original }
        else { captions = (captions + [Sentence(id: number, original: original)]).suffix(4) }
    }

    private func keep(_ text: String) {
        past = (past + [Sentence(id: number, original: text)]).suffix(2000)
        recent = (recent + [text]).suffix(3)
    }

    // MARK: Dịch

    /// Đọc và dịch mọi chữ trong một ảnh, đúng một lần.
    func translateAll(_ picture: Bitmap) async throws -> [PlacedText] {
        let blocks = try await Task.detached { () throws -> [(text: String, box: Box, lineHeight: Double)] in
            var style = SubtitleStyle()
            return groupBlocks(try Ocr(folder: Bundle.main.resourceURL!).read(picture, style: &style))
        }.value
        var placed: [PlacedText] = []
        for block in blocks {
            placed.append(PlacedText(text: try await translate(block.text, context: []), box: block.box, lineHeight: block.lineHeight,
                                     background: picture.edgeColour(block.box)))
        }
        return placed
    }

    /// Dịch lại một câu đã qua mà lúc đó chưa kịp dịch.
    func retry(_ sentence: Sentence) {
        Task {
            do { store(sentence.id, try await translate(sentence.original)) } catch { store(sentence.id, error.localizedDescription) }
        }
    }

    /// Nghĩa của từ trong câu, rồi nghĩa thường gặp nếu khác.
    func define(_ word: String, in sentence: String) async throws -> [String] {
        engine == .local ? try await local.define(word, in: sentence) : [try await translate(word, context: [sentence])]
    }

    private func pump() {
        guard !busy, !waiting.isEmpty else { return }
        let job = waiting.removeFirst()
        rush.on = waiting.contains(where: \.final)
        busy = true
        Task {
            let started = ContinuousClock.now
            do {
                if mode == .listen && engine == .local { try await follow(job) }
                else {
                    let result = try await translate(job.text) { self.show(job, $0) }
                    if job.final { store(job.id, result) }
                    show(job, result)
                }
                if job.final { journal.add(String(format: "dịch %.0f ms: %@ → %@", (ContinuousClock.now - started) / .milliseconds(1), job.text, past.last { $0.id == job.id }?.translated ?? "")) }
            } catch {
                journal.add("LỖI dịch: \(error)")
                status = error.localizedDescription
                if mode == .read { show(job, job.text) }  // chưa dịch được thì vẫn hiện câu gốc
            }
            busy = false
            pump()
        }
    }

    /// grow: Hy-MT3 viết được từ nào thì đưa ra ngay từ đó, để khỏi chờ hết câu.
    private func translate(_ text: String, context: [String]? = nil, grow: @escaping (String) -> Void = { _ in }) async throws -> String {
        let key = engine.rawValue + cacheKey(text)
        if let done = known[key] { return done }
        let before = (context ?? recent).filter { $0 != text }
        let result = switch engine {
        case .local: try await local.translate(text, names: names) { part in
            Task { @MainActor in if self.known[key] == nil { grow(part) } }
        }!
        case .apple: try await apple.translate(text, context: before)
        default: try await online.translate(text, by: engine, context: before)
        }
        known[key] = result
        return result
    }

    /// Câu đang nói: hiện dần phần bản dịch đã chắc, lần sau viết tiếp chứ không viết lại.
    private func follow(_ job: Job) async throws {
        if growing.number != job.id { growing = Growing(number: job.id) }
        let stop = job.final ? nil : rush
        if growing.behind(job.settled, job.text) {
            guard let result = try await local.translate(job.settled, names: names, begin: growing.begin(job.settled), stop: stop) else { return }
            if growing.add(job.settled, result, settled: true) { show(job, growing.shown) }
            if !waiting.isEmpty { return }  // đã có lời mới hơn
        }
        var result: String? = growing.result
        if growing.source != job.text {
            result = try await local.translate(job.text, names: names, begin: growing.begin(job.text), stop: stop)
        }
        guard let result else { return }
        if growing.add(job.text, result) || job.final { show(job, job.final ? result : growing.shown) }
        if job.final { store(job.id, result) }
    }

    private func show(_ job: Job, _ result: String) {
        guard running, !paused, job.id >= first else { return }
        if mode == .read {
            // Bản dịch về muộn vẫn hiện, đủ thời gian đọc rồi mới tắt.
            captions = [Sentence(id: job.id, original: job.text, translated: result)]
            shownAt = .now
            hiding?.cancel()
            if gone { hide(after: readingTime(result)) }
        } else if let i = captions.firstIndex(where: { $0.id == job.id }) {
            captions[i].translated = result
            if job.final && job.id == captions.last!.id { hide(after: readingTime(result) + .seconds(2)) }
        }
        draw()
    }

    /// Thời gian tối thiểu để kịp đọc một câu.
    private func readingTime(_ text: String) -> Duration { .milliseconds(max(1200, min(3500, text.count * 55))) }

    private func hide(after time: Duration) {
        hiding?.cancel()
        hiding = Task {
            guard (try? await Task.sleep(for: time)) != nil else { return }
            if mode == .listen && (busy || !waiting.isEmpty) { return }  // câu cuối còn đang dịch, dịch xong sẽ tự hẹn giờ
            captions = []
            draw()
        }
    }

    private func store(_ id: Int, _ result: String) {
        if let i = past.lastIndex(where: { $0.id == id }) { past[i].translated = result }
    }

    private func draw() {
        let translated = captions.last(where: { !$0.translated.isEmpty })?.translated ?? "", original = captions.last?.original ?? ""
        switch (mode, show) {
        case (.read, _), (_, .translation): pip.show(top: "", main: translated)
        case (_, .both): pip.show(top: original, main: translated)
        case (_, .original): pip.show(top: "", main: original)
        }
    }
}

/// Số giây CPU mà app đã dùng, cộng mọi nhân.
func cpuSeconds() -> Double {
    var u = rusage()
    getrusage(RUSAGE_SELF, &u)
    return Double(u.ru_utime.tv_sec + u.ru_stime.tv_sec) + Double(u.ru_utime.tv_usec + u.ru_stime.tv_usec) / 1e6
}

/// Số lần phải lấy một trang nhớ từ đĩa vì hệ thống đã bỏ nó khỏi RAM.
func pagesRead() -> Int {
    var u = rusage()
    getrusage(RUSAGE_SELF, &u)
    return u.ru_majflt
}
