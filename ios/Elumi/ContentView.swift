import Engine
import SwiftUI
import Translation

struct ContentView: View {
    @Bindable var model: AppModel
    @State private var picking = false
    @State private var showJournal = false
    @State private var showPast = false
    @State private var showNames = false
    @State private var showRegion = false
    @State private var showLook = false
    @State private var askKey = false
    @State private var key = ""
    @State private var picked: Picked?
    @State private var pack: TranslationSession.Configuration?
    @State private var packs: [String: LanguageAvailability.Status] = [:]
    @State private var covering = true

    private let sources = [("en", "Anh"), ("ja", "Nhật"), ("zh-Hans", "Trung"), ("ko", "Hàn")]

    var body: some View {
        VStack(spacing: 16) {
            captions
            PipPreview(pip: model.pip)
                .aspectRatio(Pip.size.width / Pip.size.height, contentMode: .fit)
                .frame(maxWidth: 420)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(.white.opacity(0.25)))
            controls
            Text(model.status).font(.footnote).foregroundStyle(.white.opacity(0.7)).multilineTextAlignment(.center)
        }
        .padding()
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        // Cả cửa sổ dùng màu nền riêng: nằm cạnh video thì phần đọc chữ không đọc lại chữ của Elumi.
        .background(Color(ownColor).ignoresSafeArea())
        .preferredColorScheme(.dark)
        .onGeometryChange(for: CGSize.self, of: \.size) { size in
            let screen = UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.screen.bounds.width }.first ?? 0
            covering = size.width > screen * 0.9
        }
        .onChange(of: picking || showRegion) { _, open in model.pip.hide(open) }
        .onChange(of: model.running) { Task { await checkPacks() } }  // gói có thể đã được tải ở nơi khác
        .sheet(isPresented: $picking) {
            AreaPicker(picture: model.picture(covering: covering)?.picture, area: $model.area)
        }
        .sheet(isPresented: $showJournal) { journal }
        .sheet(isPresented: $showPast) { PastView(model: model) }
        .sheet(isPresented: $showNames) { names }
        .sheet(isPresented: $showRegion) { RegionView(picture: model.picture(covering: covering), model: model) }
        .sheet(isPresented: $showLook) { LookView(look: $model.look) }
        .alert("Khoá \(model.engine.name)", isPresented: $askKey) {
            SecureField("Dán khoá rồi bấm Lưu", text: $key)
            Button("Lưu") { Key.save(model.engine, key.trimmingCharacters(in: .whitespacesAndNewlines)); key = "" }
            Button("Huỷ", role: .cancel) { key = "" }
        } message: { Text("Khoá chỉ nằm trong Keychain của iPad này. Để trống rồi bấm Lưu là xoá khoá cũ.") }
        .sheet(item: $picked) { WordCard(word: $0.word, sentence: $0.sentence, model: model) }
        .translationTask(pack) { session in
            do { try await session.prepareTranslation() } catch { model.journal.add("LỖI tải gói dịch: \(error)") }
            await checkPacks()
        }
        .task {
            await checkPacks()
            if ProcessInfo.processInfo.arguments.contains("do-thu") { await SelfTest(model: model).run() }
            if ProcessInfo.processInfo.arguments.contains("do-tieng") { await SelfTest(model: model).languages() }
            if ProcessInfo.processInfo.arguments.contains("do-nen") { await SelfTest(model: model).background() }
        }
    }

    private var captions: some View {
        ScrollView {
            VStack(spacing: 18) {
                ForEach(model.captions) { caption in
                    VStack(spacing: 4) {
                        if model.mode == .read || model.show != .translation {
                            TappableWords(text: caption.original, colour: Color(Look.colour(model.look.source))) { picked = Picked(word: $0, sentence: caption.original) }
                                .font(Font(model.look.font(model.look.size * 0.6)))
                        }
                        if model.mode == .read || model.show != .original {
                            Text(caption.translated).font(Font(model.look.font(model.look.size))).foregroundStyle(Color(Look.colour(model.look.text)))
                        }
                    }
                }
            }
            .multilineTextAlignment(.center)
            .frame(maxWidth: .infinity)
        }
        .defaultScrollAnchor(.bottom)
        .frame(maxHeight: .infinity)
    }

    private var controls: some View {
        VStack(spacing: 12) {
            Picker("Việc", selection: $model.mode) {
                Text("Đọc phụ đề").tag(AppModel.Mode.read)
                Text("Nghe tiếng").tag(AppModel.Mode.listen)
            }
            .pickerStyle(.segmented).disabled(model.running)
            if model.mode == .listen {
                Picker("Tiếng trong video", selection: $model.language) {
                    Text("Tự nhận ra").tag("")
                    ForEach(Listener.languages, id: \.0) { Text("Tiếng \($0.1)").tag($0.0) }
                }
                .pickerStyle(.segmented).disabled(model.running)
                Picker("Hiện", selection: $model.show) {
                    Text("Cả hai").tag(AppModel.Show.both)
                    Text("Chỉ bản dịch").tag(AppModel.Show.translation)
                    Text("Chỉ lời gốc").tag(AppModel.Show.original)
                }
                .pickerStyle(.segmented)
            }
            Picker("Dịch bằng", selection: $model.engine) {
                ForEach(Translator.allCases, id: \.self) { Text($0.name) }
            }
            .pickerStyle(.segmented)
            if model.engine == .local && !FileManager.default.fileExists(atPath: LocalTranslator.file.path) {
                Text("Chưa có file \(LocalModel.fileName) trong thư mục của Elumi.").font(.footnote).foregroundStyle(.orange)
            }
            if model.engine == .apple { packButtons }
            if model.engine.needsKey { Button("Nhập khoá \(model.engine.name)") { askKey = true }.font(.footnote).buttonStyle(.bordered) }
            HStack {
                Text("Cỡ chữ")
                Slider(value: $model.look.size, in: 18...72)
                Button("Kiểu chữ") { showLook = true }.font(.footnote).buttonStyle(.bordered)
            }
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 125))], spacing: 12) {  // một hàng thì chữ trên nút bị cắt
                Button(model.running ? "Dừng" : "Bắt đầu") { model.running ? model.stop() : model.start() }.fontWeight(.bold)
                if model.running { Button(model.paused ? "Tiếp tục" : "Tạm dừng") { model.pause(!model.paused) } }
                if model.mode == .read { Button("Chọn vùng") { picking = true }.disabled(!model.running) }
                Button("Cửa sổ nổi") { model.pip.toggle() }
                Button("Câu đã qua") { showPast = true }
                Menu("Thêm") {
                    Button("Dịch một vùng màn hình") { showRegion = true }
                    Button("Bảng tên") { showNames = true }
                    Button("Số đo") { showJournal = true }
                }
            }
            .buttonStyle(.bordered).lineLimit(1)
        }
        .foregroundStyle(.white)
        .tint(.white)
        .frame(maxWidth: 560)
    }

    private var packButtons: some View {
        HStack {
            ForEach(sources, id: \.0) { code, name in
                if packs[code] == .supported {
                    Button("Tải gói \(name) → Việt") {
                        pack = TranslationSession.Configuration(source: Locale.Language(identifier: code), target: AppleTranslator.vietnamese, preferredStrategy: .lowLatency)
                    }
                    .font(.footnote).buttonStyle(.bordered)
                }
            }
        }
    }

    private func checkPacks() async {
        for (code, _) in sources { packs[code] = await AppleTranslator.status(code) }
    }

    private var names: some View {
        NavigationStack {
            TextEditor(text: $model.names).autocorrectionDisabled().textInputAutocapitalization(.never).padding()
                .navigationTitle("Bảng tên")
                .toolbar { CloseButton() }
                .safeAreaInset(edge: .bottom) {
                    Text("Mỗi dòng một tên, ví dụ: 白月 = Bạch Nguyệt. Chỉ Hy-MT3 dùng bảng này.").font(.footnote).padding()
                }
        }
    }

    private var journal: some View {
        NavigationStack {
            ScrollView {
                Text(model.journal.lines.joined(separator: "\n")).font(.caption.monospaced()).textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading).padding()
            }
            .defaultScrollAnchor(.bottom)
            .navigationTitle("Số đo")
            .toolbar {
                ShareLink(item: model.journal.file)
                Button("Đo thử") { Task { await SelfTest(model: model).run() } }
                CloseButton()
            }
        }
    }
}

/// Đóng tấm đang mở. Vuốt xuống cũng đóng được, nhưng danh sách dài thì vuốt dễ thành cuộn.
struct CloseButton: View {
    @Environment(\.dismiss) private var dismiss
    var body: some View { Button("Xong") { dismiss() } }
}

/// Từ vừa bấm và câu chứa nó.
struct Picked: Identifiable {
    let word: Word, sentence: String
    var id: Int { word.id }
}

/// Các câu đã qua, câu mới nhất ở dưới. Chỉ nằm trong bộ nhớ, tắt app là mất.
struct PastView: View {
    let model: AppModel
    @State private var picked: Picked?

    var body: some View {
        NavigationStack {
            List(model.past) { sentence in
                VStack(alignment: .leading, spacing: 4) {
                    Text(sentence.time, style: .time).font(.caption).foregroundStyle(.secondary)
                    TappableWords(text: sentence.original) { picked = Picked(word: $0, sentence: sentence.original) }
                    if sentence.translated.isEmpty {
                        Button("Dịch câu này") { model.retry(sentence) }.buttonStyle(.bordered).font(.footnote)
                    } else {
                        Text(sentence.translated).textSelection(.enabled)
                    }
                }
            }
            .defaultScrollAnchor(.bottom)
            .overlay { if model.past.isEmpty { Text("Chưa có câu nào.") } }
            .navigationTitle("Các câu đã qua")
            .toolbar { CloseButton() }
        }
        .preferredColorScheme(.dark)
        .sheet(item: $picked) { WordCard(word: $0.word, sentence: $0.sentence, model: model) }
    }
}

/// Kéo trên ảnh màn hình để chọn chỗ có phụ đề.
struct AreaPicker: View {
    let picture: CGImage?
    @Binding var area: CGRect?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(spacing: 12) {
            if let picture {
                Text(area == nil ? "Elumi đang tự tìm phụ đề. Nếu tìm sai, kéo một khung quanh chỗ hiện phụ đề." : "Kéo một khung quanh chỗ hiện phụ đề").font(.headline)
                PictureWithBox(image: picture, area: Binding(get: { area ?? .zero }, set: { area = $0 }))
            } else {
                Text("Chưa có ảnh màn hình. Mở video lên vài giây rồi quay lại đây.")
            }
            HStack {
                Button("Tự tìm phụ đề") { area = nil }.disabled(area == nil)
                Button("Xong") { dismiss() }.fontWeight(.bold)
            }
            .buttonStyle(.bordered)
        }
        .padding()
    }
}
