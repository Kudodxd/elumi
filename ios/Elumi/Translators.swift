import Engine
import Foundation
import NaturalLanguage
import Translation

/// Các mục của “Dịch bằng”, như bản Mac.
enum Translator: String, CaseIterable {
    case local, apple, google, deepl, claude
    var name: String {
        switch self {
        case .local: "Hy-MT3 1.8B"
        case .apple: "Apple"
        case .google: "Google"
        case .deepl: "DeepL"
        case .claude: "Claude"
        }
    }
    var needsKey: Bool { self == .deepl || self == .claude }
}

struct Trouble: LocalizedError {
    let errorDescription: String?
    init(_ text: String) { errorDescription = text }
}

/// Công tắc bật tắt được từ luồng khác.
final class Flag: @unchecked Sendable {
    private let lock = NSLock()
    private var value = false
    var on: Bool {
        get { lock.withLock { value } }
        set { lock.withLock { value = newValue } }
    }
}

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
        // Câu có chữ Hán, kana hay Hangul thì chắc chắn không phải tiếng Việt, dù các câu trước là gì.
        let asian = text.range(of: "[\\u3041-\\u30ff\\u3400-\\u9fff\\uac00-\\ud7af]", options: .regularExpression) != nil
        recognizer.languageConstraints = asian ? [.simplifiedChinese, .traditionalChinese, .japanese, .korean] : Self.known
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

    private func open() throws -> LocalModel {
        if model == nil { model = try LocalModel(path: Self.file.path) }
        return model!
    }

    /// nil nếu bị ngắt vì stop vừa bật.
    func translate(_ text: String, names: String = "", begin: String = "", stop: Flag? = nil) throws -> String? {
        try open().translate(text, names: parseNames(names), begin: begin, stop: { stop?.on ?? false })
    }

    func define(_ word: String, in sentence: String) throws -> [String] { try open().define(word, in: sentence) }

    var speed: LocalModel.Speed? { model?.speed }

    func unload() { model = nil }
}
