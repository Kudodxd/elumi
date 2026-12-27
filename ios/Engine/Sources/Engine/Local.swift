// Hy-MT3 1.8B chạy ngay trên máy bằng llama.cpp. Lời nhắc giống man_dich/translators/local.py.
import Foundation
import llama

public struct ModelError: Error, CustomStringConvertible {
    public let description: String
}

/// Mỗi dòng một tên: “白月 = Bạch Nguyệt”. Dòng sai mẫu được bỏ qua.
public func parseNames(_ text: String) -> [(String, String)] {
    text.split(separator: "\n").compactMap { line in
        let parts = line.split(separator: "=", maxSplits: 1).map { $0.trimmingCharacters(in: .whitespaces) }
        return parts.count == 2 && !parts[0].isEmpty && !parts[1].isEmpty ? (parts[0], parts[1]) : nil
    }
}

func buildPrompt(_ text: String, names: [(String, String)]) -> String {
    let used = names.filter { text.range(of: $0.0, options: .caseInsensitive) != nil }.map { "\($0.0) 翻译成 \($0.1)" }
    return (used.isEmpty ? "" : "参考下面的翻译：\n" + used.joined(separator: "\n") + "\n\n")
        + "将以下文本翻译为越南语，注意只需要输出翻译后的结果，不要额外解释：\n\n\(text)"
}

func buildWordPrompt(_ word: String, in sentence: String) -> String {
    "参考句子：\(sentence)\n\n将上面句子中的词语“\(word)”翻译为越南语，注意只需要输出这个词的翻译，不要额外解释："
}

/// Không an toàn khi gọi từ nhiều luồng cùng lúc.
public final class LocalModel {
    public static let fileName = "Hy-MT3-1.8B-TQ2_0.gguf"  // bản 1,25 bit, làm ra bằng doi-model.py
    public struct Speed: Sendable {
        public var promptTokens = 0, promptSeconds = 0.0, tokens = 0, seconds = 0.0
    }

    public private(set) var speed = Speed()  // của lần dịch gần nhất
    private let model, context: OpaquePointer
    private let batch: OpaquePointer
    private let pool: OpaquePointer
    private let size = 1024
    private var kept: [llama_token] = []  // lời nhắc của câu trước

    /// Chỉ chạy bằng CPU: iOS chặn card đồ hoạ khi app ở nền, mà xem video thì app luôn ở nền. Đo trên iPad Air 4,
    /// card đồ hoạ cũng không viết nhanh hơn CPU 4 luồng (18 so với 19 từ/giây), lại mất 21 giây để mở.
    /// Mỗi từ viết ra phải đọc hết model. Để model ở dạng file ánh xạ (mapped) thì khi thiếu RAM hệ thống bỏ nó ra
    /// trước tiên rồi lại đọc từ đĩa, nên ở đây chép hẳn vào RAM.
    public init(path: String, threads: Int = 4, mapped: Bool = false) throws {
        llama_log_set({ _, _, _ in }, nil)
        llama_backend_init()
        var settings = llama_model_default_params()
        settings.n_gpu_layers = 0
        settings.load_mode = mapped ? LLAMA_LOAD_MODE_MMAP : LLAMA_LOAD_MODE_NONE
        var none: [ggml_backend_dev_t?] = [nil]  // danh sách thiết bị rỗng: không đụng tới card đồ hoạ
        let opened = none.withUnsafeMutableBufferPointer { list in
            settings.devices = list.baseAddress
            return llama_model_load_from_file(path, settings)
        }
        guard let model = opened else { throw ModelError(description: "Không mở được model dịch.") }
        var options = llama_context_default_params()
        (options.n_ctx, options.n_batch, options.n_ubatch) = (UInt32(size), UInt32(size), 256)
        (options.n_threads, options.n_threads_batch) = (Int32(threads), Int32(threads))
        (options.offload_kqv, options.op_offload) = (false, false)
        guard let context = llama_init_from_model(model, options), let batch = llama_batch_ext_init(context) else {
            llama_model_free(model)
            throw ModelError(description: "Không đủ bộ nhớ cho model dịch.")
        }
        guard let pool = Self.urgentPool(threads) else { throw ModelError(description: "Không đủ bộ nhớ cho model dịch.") }
        (self.model, self.context, self.batch, self.pool) = (model, context, batch, pool)
        llama_attach_threadpool(context, pool, pool)
    }

    /// Các luồng tính được giữ lại và mang cùng mức ưu tiên với luồng gọi. ggml tự tạo luồng ở mức mặc định, mức mà
    /// hệ thống hạ xuống khi app ở nền.
    private static func urgentPool(_ threads: Int) -> OpaquePointer? {
        var settings = ggml_threadpool_params_default(Int32(threads))
        settings.poll = 0
        guard let pool = ggml_threadpool_new(&settings) else { return nil }
        let space = ggml_init(ggml_init_params(mem_size: 1 << 20, mem_buffer: nil, no_alloc: false))
        defer { ggml_free(space) }
        let graph = ggml_new_graph(space)
        ggml_build_forward_expand(graph, ggml_map_custom1(space, ggml_new_tensor_1d(space, GGML_TYPE_F32, 1), { _, _, which, _, _ in
            #if canImport(Darwin)
            if which > 0 { pthread_set_qos_class_self_np(QOS_CLASS_USER_INITIATED, 0) }
            #endif
        }, Int32(threads), nil))
        var plan = ggml_graph_plan(graph, Int32(threads), pool)
        ggml_graph_compute(graph, &plan)
        return pool
    }

    deinit {
        llama_batch_ext_free(batch)
        llama_free(context)
        ggml_threadpool_free(pool)
        llama_model_free(model)
    }

    /// Bản dịch bắt đầu bằng begin, tức phần đã hiện của câu đang nói. nil nếu bị stop() ngắt giữa chừng.
    /// Không gửi kèm các câu trước như bản Mac: iPad Air 4 chỉ đọc được khoảng 28 từ/giây, nên ba câu kèm theo
    /// làm chậm thêm hơn một giây.
    /// grow nhận phần đã viết sau mỗi từ.
    public func translate(_ text: String, names: [(String, String)] = [], begin: String = "", stop: () -> Bool = { false },
                          grow: (String) -> Void = { _ in }) throws -> String? {
        guard text.contains(where: \.isLetter) else { return text }  // chỉ có số và dấu: giữ nguyên
        guard let result = try ask(buildPrompt(text, names: names), begin: begin, stop: stop, grow: grow) else { return nil }
        if result.isEmpty { throw ModelError(description: "Model trên máy không trả về bản dịch.") }
        return result
    }

    /// Nghĩa của từ trong câu, rồi nghĩa khi đứng riêng nếu khác. Model nhỏ hay sai khi chỉ hỏi một cách.
    public func define(_ word: String, in sentence: String) throws -> [String] {
        let here = try ask(buildWordPrompt(word, in: sentence))!, alone = try translate(word)!
        return here.isEmpty || here.lowercased() == alone.lowercased() ? [alone] : [here, alone]
    }

    private func tokens(_ text: String) -> [llama_token] {
        var out = [llama_token](repeating: 0, count: text.utf8.count + 8)
        let n = llama_tokenize(llama_model_get_vocab(model), text, Int32(text.utf8.count), &out, Int32(out.count), false, true)
        return Array(out.prefix(Int(max(0, n))))
    }

    private func feed(_ tokens: [llama_token], at start: Int) throws {
        llama_batch_ext_clear(batch)
        for (i, token) in tokens.enumerated() {
            let index = llama_batch_ext_add_token(batch, 0, token)
            var position = llama_pos(start + i)
            guard index >= 0, llama_batch_ext_set_pos(batch, index, &position) else { throw ModelError(description: "Câu quá dài.") }
            _ = llama_batch_ext_set_output_logits(batch, index, i == tokens.count - 1)
        }
        guard llama_process(context, LLAMA_PROCESS_TYPE_DECODE, batch) == 0 else { throw ModelError(description: "Model dịch bị ngắt.") }
    }

    private func ask(_ prompt: String, begin: String = "", stop: () -> Bool = { false }, grow: (String) -> Void = { _ in }) throws -> String? {
        let vocab = llama_model_get_vocab(model)
        let input = tokens("<｜hy_begin▁of▁sentence｜><｜hy_User｜>\(prompt)<｜hy_Assistant｜>") + tokens(begin)
        guard input.count < size - 64 else { throw ModelError(description: "Câu quá dài.") }
        // Luôn lấy từ có điểm cao nhất: cùng một câu luôn ra cùng một bản dịch.
        let sampler = llama_sampler_chain_init(llama_sampler_chain_default_params())!
        defer { llama_sampler_free(sampler) }
        llama_sampler_chain_add(sampler, llama_sampler_init_penalties(llama_vocab_n_tokens(vocab), 64, 1.05, 0, 0))
        llama_sampler_chain_add(sampler, llama_sampler_init_greedy())

        let clock = ContinuousClock(), started = clock.now
        // Đầu lời nhắc câu nào cũng giống nhau: phần trùng với câu trước đã nằm trong bộ nhớ, khỏi đọc lại.
        let memory = llama_get_memory(context)
        var same = min(zip(kept, input).prefix { $0 == $1 }.count, input.count - 1)
        if !llama_memory_seq_rm(memory, 0, llama_pos(same), -1) {
            llama_memory_clear(memory, true)
            same = 0
        }
        kept = []
        try feed(Array(input[same...]), at: same)
        kept = input
        llama_synchronize(context)
        let read = clock.now
        var bytes = begin.utf8.map { CChar(bitPattern: $0) }, piece = [CChar](repeating: 0, count: 256), count = 0
        while input.count + count < size {
            if stop() { return nil }
            let token = llama_sampler_sample(sampler, context, -1)
            if llama_vocab_is_eog(vocab, token) { break }
            let length = llama_token_to_piece(vocab, token, &piece, Int32(piece.count), 0, false)
            if count > 0 && piece[0] == 32 { grow(Self.text(bytes)) }  // sang từ mới: các từ trước đã trọn
            bytes += piece.prefix(Int(max(0, length)))
            try feed([token], at: input.count + count)
            count += 1
        }
        speed = Speed(promptTokens: input.count - same, promptSeconds: (read - started) / .seconds(1),
                      tokens: count, seconds: (clock.now - read) / .seconds(1))
        return Self.text(bytes)
    }

    private static func text(_ bytes: [CChar]) -> String {
        String(decoding: bytes.map { UInt8(bitPattern: $0) }, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
    }
}
