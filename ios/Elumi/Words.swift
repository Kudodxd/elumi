import SwiftUI
import UIKit

/// Từ trong câu và cách đọc của nó, nhờ bộ tách từ có sẵn trong iPadOS. Chuyển từ man_dich/words.py.
struct Word: Identifiable, Equatable {
    let text: String, range: NSRange, reading: String  // pinyin của chữ Hán, kana của chữ Nhật
    var id: Int { range.location }
}

func words(_ text: String) -> [Word] {
    // Có kana là tiếng Nhật, chỉ có chữ Hán là tiếng Trung; còn lại để hệ thống tự nhận ra.
    let han = "[\\u3400-\\u9fff]"
    let language = text.range(of: "[\\u3041-\\u30ff]", options: .regularExpression) != nil ? "ja"
        : text.range(of: han, options: .regularExpression) != nil ? "zh-Hans" : nil
    let string = text as NSString
    let tokenizer = CFStringTokenizerCreate(nil, string, CFRange(location: 0, length: string.length), kCFStringTokenizerUnitWord,
                                            language.map { Locale(identifier: $0) as CFLocale })
    var found: [Word] = []
    while CFStringTokenizerAdvanceToNextToken(tokenizer) != [] {
        let token = CFStringTokenizerGetCurrentTokenRange(tokenizer)
        let range = NSRange(location: token.location, length: token.length), part = string.substring(with: range)
        var reading = ""
        if language != nil, part.range(of: han, options: .regularExpression) != nil,
           let latin = CFStringTokenizerCopyCurrentTokenAttribute(tokenizer, kCFStringTokenizerAttributeLatinTranscription) as? String {
            reading = language == "ja" ? latin.applyingTransform(.latinToHiragana, reverse: false) ?? "" : latin
        }
        found.append(Word(text: part, range: range, reading: reading))
    }
    return found
}

/// Lời gốc mà mỗi từ đều bấm được.
struct TappableWords: View {
    let text: String
    var colour = Color.yellow
    let onTap: (Word) -> Void

    var body: some View {
        let all = words(text)
        Text(linked(all)).environment(\.openURL, OpenURLAction { url in
            if let word = all.first(where: { "tu:\($0.id)" == url.absoluteString }) { onTap(word) }
            return .handled
        })
    }

    private func linked(_ all: [Word]) -> AttributedString {
        var out = AttributedString(text)
        for word in all {
            guard let range = Range(word.range, in: text), let place = Range(range, in: out) else { continue }
            out[place].link = URL(string: "tu:\(word.id)")
            out[place].foregroundColor = colour
        }
        return out
    }
}

/// Thẻ nghĩa của từ. Nghĩa do bộ dịch đang chọn trả lời, không phải từ điển, nên có thể sai.
struct WordCard: View {
    let word: Word, sentence: String, model: AppModel
    @State private var meaning = "…"
    @State private var showDictionary = false

    var body: some View {
        VStack(spacing: 12) {
            Text(word.text).font(.largeTitle.bold())
            if !word.reading.isEmpty { Text(word.reading).font(.title3).foregroundStyle(.secondary) }
            Text(meaning).font(.title2).multilineTextAlignment(.center)
            if UIReferenceLibraryViewController.dictionaryHasDefinition(forTerm: word.text) {
                Button("Mở từ điển của iPadOS") { showDictionary = true }.buttonStyle(.bordered)
            }
            CloseButton().buttonStyle(.bordered)
        }
        .padding()
        .presentationDetents([.medium])
        .task {
            do { meaning = try await model.define(word.text, in: sentence).joined(separator: "\n") } catch { meaning = error.localizedDescription }
        }
        .sheet(isPresented: $showDictionary) { DictionaryPage(term: word.text) }
    }

    private struct DictionaryPage: UIViewControllerRepresentable {
        let term: String
        func makeUIViewController(context: Context) -> UIReferenceLibraryViewController { UIReferenceLibraryViewController(term: term) }
        func updateUIViewController(_ controller: UIReferenceLibraryViewController, context: Context) {}
    }
}
