// Cầu nối tới Apple Translation, dịch ngay trên máy. Cần macOS 26.4 trở lên.
//
// Mỗi dòng vào là một yêu cầu JSON, mỗi dòng ra là một câu trả lời JSON:
//   {"op":"status","source":"ja","target":"vi"}               -> {"status":"installed"}
//   {"op":"translate","target":"vi","texts":[…],"context":[…]} -> {"texts":[…],"source":"ja"}
// Bỏ trống source thì tự đoán ngôn ngữ, đoán chung với các câu trước cho đỡ nhầm.
// Lỗi: {"error":"…"}, thiếu gói ngôn ngữ thì có thêm "missing":"es".
// Chương trình không bao giờ tự tải gói ngôn ngữ.
import Foundation
import NaturalLanguage
import Translation

struct Request: Decodable {
    let op: String
    let source: String?
    let target: String
    let texts: [String]?
    let context: [String]?
}

@main
struct AppleTranslate {
    static var sessions: [String: TranslationSession] = [:]
    static let known: [NLLanguage] = [
        .simplifiedChinese, .traditionalChinese, .japanese, .korean, .english, .french, .spanish, .german,
        .italian, .portuguese, .russian, .thai, .indonesian, .vietnamese,
    ]

    static func main() async {
        while let line = readLine() {
            var reply: [String: Any]
            do {
                reply = try await handle(JSONDecoder().decode(Request.self, from: Data(line.utf8)))
            } catch {
                reply = ["error": "\(error)"]
            }
            let data = try! JSONSerialization.data(withJSONObject: reply)
            FileHandle.standardOutput.write(data + Data("\n".utf8))
        }
    }

    static func guess(_ texts: [String], _ context: [String]) -> String {
        let recognizer = NLLanguageRecognizer()
        recognizer.languageConstraints = known
        recognizer.processString((context + texts + texts).joined(separator: "\n"))
        return recognizer.dominantLanguage?.rawValue ?? "en"
    }

    static func handle(_ request: Request) async throws -> [String: Any] {
        let code = request.source ?? guess(request.texts ?? [], request.context ?? [])
        let source = Locale.Language(identifier: code)
        let target = Locale.Language(identifier: request.target)
        if request.op == "status" {
            var reply: [String: Any] = [:]
            for (name, strategy) in [("status", TranslationSession.Strategy.lowLatency), ("status_high", .highFidelity)] {
                switch await LanguageAvailability(preferredStrategy: strategy).status(from: source, to: target) {
                case .installed: reply[name] = "installed"
                case .supported: reply[name] = "supported"
                case .unsupported: reply[name] = "unsupported"
                @unknown default: reply[name] = "unknown"
                }
            }
            return reply
        }
        if code == request.target { return ["texts": request.texts ?? [], "source": code] }
        let pair = code + ">" + request.target
        if sessions[pair] == nil {
            // Ưu tiên bản nhanh; máy chỉ có bản kỹ thì dùng bản kỹ.
            var ready: TranslationSession.Strategy?
            for strategy in [TranslationSession.Strategy.lowLatency, .highFidelity] where ready == nil {
                if await LanguageAvailability(preferredStrategy: strategy).status(from: source, to: target) == .installed {
                    ready = strategy
                }
            }
            guard let ready else { return ["error": "chưa cài gói ngôn ngữ", "missing": code] }
            sessions[pair] = TranslationSession(installedSource: source, target: target, preferredStrategy: ready)
        }
        let session = sessions[pair]!
        let batch = (request.texts ?? []).enumerated().map {
            TranslationSession.Request(sourceText: $0.element, clientIdentifier: String($0.offset))
        }
        do {
            let responses = try await session.translations(from: batch)
            var texts = Array(repeating: "", count: batch.count)
            for r in responses {
                if let id = r.clientIdentifier, let i = Int(id) { texts[i] = r.targetText }
            }
            return ["texts": texts, "source": code]
        } catch {
            sessions[pair] = nil  // lần sau mở phiên mới
            throw error
        }
    }
}
