import Engine
import Foundation
import NaturalLanguage
import Translation

/// Apple Translation, dịch ngay trên máy. Cách gọi giống helpers/apple_translate.swift của bản Mac.
actor AppleTranslator {
    static let vietnamese = Locale.Language(identifier: "vi")
    static let known: [NLLanguage] = [
        .simplifiedChinese, .traditionalChinese, .japanese, .korean, .english, .french, .spanish, .german,
        .italian, .portuguese, .russian, .thai, .indonesian, .vietnamese,
    ]
    private var sessions: [String: TranslationSession] = [:]

    static func status(_ code: String) async -> LanguageAvailability.Status {
        await LanguageAvailability(preferredStrategy: .lowLatency).status(from: Locale.Language(identifier: code), to: vietnamese)
    }

    func translate(_ text: String, context: [String]) async throws -> String {
        let recognizer = NLLanguageRecognizer()
        recognizer.languageConstraints = Self.known
        recognizer.processString((context + [text, text]).joined(separator: "\n"))
        let code = recognizer.dominantLanguage?.rawValue ?? "en"
        if code == "vi" { return text }
        if sessions[code] == nil {
            guard await Self.status(code) == .installed else { throw Trouble("Chưa có gói dịch của Apple cho ngôn ngữ “\(code)”.") }
            sessions[code] = TranslationSession(installedSource: Locale.Language(identifier: code), target: Self.vietnamese, preferredStrategy: .lowLatency)
        }
        do {
            return try await sessions[code]!.translate(text).targetText
        } catch {
            sessions[code] = nil  // lần sau mở phiên mới
            throw error
        }
    }
}

/// Hy-MT3 1.8B bản 4 bit. App hiện trên màn hình thì chạy bằng card đồ hoạ, app ở nền thì bằng CPU.
actor LocalTranslator {
    static let file = URL.documentsDirectory.appending(path: LocalModel.fileName)
    private var model: LocalModel?
    private var settings: (gpu: Bool, threads: Int)?

    /// Bản dịch và tốc độ của model.
    func translate(_ text: String, context: [String], gpu: Bool, threads: Int = 2) throws -> (String, LocalModel.Speed) {
        if model == nil || settings! != (gpu, threads) {
            model = nil  // bỏ bản cũ trước: máy không đủ RAM cho cả hai
            model = try LocalModel(path: Self.file.path, gpu: gpu, threads: threads)
            settings = (gpu, threads)
        }
        do {
            return (try model!.translate(text, context: context), model!.speed)
        } catch {
            model = nil  // có thể vừa bị chặn card đồ hoạ vì app xuống nền; lần sau mở lại
            throw error
        }
    }

    func unload() { model = nil }
}
