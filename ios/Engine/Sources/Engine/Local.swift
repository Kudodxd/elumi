// Hy-MT3 1.8B chạy ngay trên máy bằng llama.cpp. Lời nhắc giống man_dich/translators/local.py.
import Foundation
import llama

public struct ModelError: Error, CustomStringConvertible {
    public let description: String
}

public func buildPrompt(_ text: String, context: [String]) -> String {
    if context.isEmpty { return "将以下文本翻译为越南语，注意只需要输出翻译后的结果，不要额外解释：\n\n\(text)" }
    return "【背景信息】\n" + context.joined(separator: "\n") + "\n\n请结合背景信息将以下文本翻译为越南语。\n\n【待翻译文本】\n\(text)"
}

/// Không an toàn khi gọi từ nhiều luồng cùng lúc.
public final class LocalModel {
    public static let fileName = "Hy-MT3-1.8B-Q4_K_M.gguf"
    public struct Speed: Sendable {
        public var promptTokens = 0, promptSeconds = 0.0, tokens = 0, seconds = 0.0
    }

    public private(set) var speed = Speed()  // của lần dịch gần nhất
    private let model, context: OpaquePointer
    private let batch: OpaquePointer
    private let size = 1024

    /// gpu: chỉ dùng được khi app đang hiện trên màn hình; iOS chặn card đồ hoạ khi app chạy nền.
    public init(path: String, gpu: Bool, threads: Int) throws {
        llama_log_set({ _, _, _ in }, nil)
        llama_backend_init()
        var settings = llama_model_default_params()
        settings.n_gpu_layers = gpu ? -1 : 0
        settings.load_mode = LLAMA_LOAD_MODE_MMAP
        var none: [ggml_backend_dev_t?] = [nil]  // danh sách thiết bị rỗng: không đụng tới card đồ hoạ
        let opened = none.withUnsafeMutableBufferPointer { list in
            if !gpu { settings.devices = list.baseAddress }
            return llama_model_load_from_file(path, settings)
        }
        guard let model = opened else { throw ModelError(description: "Không mở được model dịch.") }
        var options = llama_context_default_params()
        (options.n_ctx, options.n_batch, options.n_ubatch) = (UInt32(size), UInt32(size), 256)
        (options.n_threads, options.n_threads_batch) = (Int32(threads), Int32(threads))
        (options.offload_kqv, options.op_offload) = (gpu, gpu)
        guard let context = llama_init_from_model(model, options), let batch = llama_batch_ext_init(context) else {
            llama_model_free(model)
            throw ModelError(description: "Không đủ bộ nhớ cho model dịch.")
        }
        (self.model, self.context, self.batch) = (model, context, batch)
    }

    deinit {
        llama_batch_ext_free(batch)
        llama_free(context)
        llama_model_free(model)
    }

    public func translate(_ text: String, context: [String]) throws -> String {
        guard text.contains(where: \.isLetter) else { return text }  // chỉ có số và dấu: giữ nguyên
        var result = try ask(buildPrompt(text, context: context))
        if !context.isEmpty && (result.isEmpty || result.count > 40 + 7 * text.count) {
            result = try ask(buildPrompt(text, context: []))  // model dịch lẫn cả các câu trước
        }
        if result.isEmpty { throw ModelError(description: "Model trên máy không trả về bản dịch.") }
        return result
    }

    func tokens(_ prompt: String) -> [llama_token] {
        let text = "<｜hy_begin▁of▁sentence｜><｜hy_User｜>\(prompt)<｜hy_Assistant｜>"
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

    private func ask(_ prompt: String) throws -> String {
        let vocab = llama_model_get_vocab(model), input = tokens(prompt)
        guard input.count < size - 64 else { throw ModelError(description: "Câu quá dài.") }
        // Luôn lấy từ có điểm cao nhất: cùng một câu luôn ra cùng một bản dịch.
        let sampler = llama_sampler_chain_init(llama_sampler_chain_default_params())!
        defer { llama_sampler_free(sampler) }
        llama_sampler_chain_add(sampler, llama_sampler_init_penalties(llama_vocab_n_tokens(vocab), 64, 1.05, 0, 0))
        llama_sampler_chain_add(sampler, llama_sampler_init_greedy())

        let clock = ContinuousClock(), started = clock.now
        llama_memory_clear(llama_get_memory(context), true)
        try feed(input, at: 0)
        llama_synchronize(context)
        let read = clock.now
        var bytes: [CChar] = [], piece = [CChar](repeating: 0, count: 256), count = 0
        while input.count + count < size {
            let token = llama_sampler_sample(sampler, context, -1)
            if llama_vocab_is_eog(vocab, token) { break }
            let length = llama_token_to_piece(vocab, token, &piece, Int32(piece.count), 0, false)
            bytes += piece.prefix(Int(max(0, length)))
            try feed([token], at: input.count + count)
            count += 1
        }
        speed = Speed(promptTokens: input.count, promptSeconds: (read - started) / .seconds(1),
                      tokens: count, seconds: (clock.now - read) / .seconds(1))
        return String(decoding: bytes.map { UInt8(bitPattern: $0) }, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
    }
}
