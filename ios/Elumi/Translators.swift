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

/// Hy-MT3 1.8B bản 4 bit, mở ra ở câu đầu tiên.
actor LocalTranslator {
    static let file = URL.documentsDirectory.appending(path: LocalModel.fileName)
    private var model: LocalModel?

    /// Bản dịch và tốc độ của model. Không gửi kèm các câu trước như bản Mac: iPad Air 4 chỉ đọc được khoảng
    /// 28 từ/giây, nên ba câu kèm theo làm chậm thêm hơn một giây.
    func translate(_ text: String) throws -> (String, LocalModel.Speed) {
        if model == nil { model = try LocalModel(path: Self.file.path) }
        return (try model!.translate(text, context: []), model!.speed)
    }

    func unload() { model = nil }
}
