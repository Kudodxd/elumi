/// Đoán tiếng đang nói: cùng một đoạn tiếng cho từng ngôn ngữ nghe thử, rồi xem ngôn ngữ nào nghe ra được. Độ tin cậy của
/// bộ nghe chưa đủ, vì bộ nghe tiếng Trung vẫn tin 0,87 khi chép ra chữ Latinh của câu tiếng Anh; nên phải đúng cả loại chữ.
public struct Trial {
    public let code: String, text: String, sure: Double

    public init(code: String, text: String, sure: Double) { (self.code, self.text, self.sure) = (code, text, sure) }

    /// Độ tin cậy nhân với phần chữ đúng là chữ của ngôn ngữ đó.
    public var score: Double {
        var latin = 0.0, han = 0.0, kana = 0.0, hangul = 0.0, soft = false  // soft: có hiragana
        for c in text.unicodeScalars where c.properties.isAlphabetic {
            switch c.value {
            case 0x3041...0x30ff: (kana, soft) = (kana + 1, soft || c.value < 0x30a0)
            case 0x3400...0x9fff: han += 1
            case 0xac00...0xd7a3: hangul += 1
            default: latin += 1
            }
        }
        let own = switch code.prefix(2) {
        case "zh": han
        // Cả câu chỉ có chữ Hán thì là tiếng Trung; chỉ có katakana thì thường là tiếng Anh, như グッドモーニング.
        case "ja": soft ? kana + han : 0
        case "ko": hangul
        default: latin
        }
        return own == 0 ? 0 : sure * own / (latin + han + kana + hangul)
    }
}

/// Có phải chữ của ngôn ngữ đó không. nil: katakana, vì bộ nghe tiếng Nhật cũng chép tiếng Anh thành katakana.
private func isOwn(_ c: Unicode.Scalar, _ code: String) -> Bool? {
    switch code.prefix(2) {
    case "zh": 0x3400...0x9fff ~= c.value
    case "ja": 0x30a0...0x30ff ~= c.value ? nil : 0x3400...0x9fff ~= c.value || 0x3041...0x309f ~= c.value
    case "ko": 0xac00...0xd7a3 ~= c.value
    default: true
    }
}

/// Giây mà người ta bắt đầu nói ngôn ngữ đó, nil nếu không có. Đoạn nghe thử còn dính tiếng cũ ở đầu, chỗ đó bộ nghe chép bừa
/// với độ tin cậy thấp: tìm chỗ mà từ đó tới cuối đáng tin nhất. words: chữ, độ tin cậy, giây bắt đầu và kết thúc của từng từ.
public func spokenStart(_ words: [(String, Double, Double, Double)], of code: String) -> Double? {
    var sum = 0.0, best = 0.0, start: Double?
    for (text, sure, from, to) in words.reversed() {
        let letters = text.unicodeScalars.filter(\.properties.isAlphabetic)
        for c in letters { sum += isOwn(c, code).map { ($0 ? sure : 0) - 0.4 } ?? 0 }
        // Bằng nhau là katakana đứng ngay trước, lấy luôn. Từ đầu tiên có khi bị ghi là bắt đầu sớm hơn thật vài giây.
        if !letters.isEmpty && (sum > best || start != nil && sum == best) { (best, start) = (sum, max(from, to - 0.6)) }
    }
    return start
}

/// Bỏ phần đuôi không phải chữ của ngôn ngữ đó: lúc video đổi tiếng, bộ nghe cũ còn chép bừa vài chữ của tiếng mới.
public func ownPart(_ text: String, of code: String) -> String {
    guard let end = text.unicodeScalars.lastIndex(where: { isOwn($0, code) == true }) else { return "" }
    return String(text[...end]) + text[text.index(after: end)...].prefix { "。！？.!?".contains($0) }
}

/// Các đoạn tiếng gần nhất, bỏ những chỗ im lâu. Mọi mốc thời gian là số giây có tiếng tính từ lúc bắt đầu nghe.
public struct Recent<Sound> {
    private var parts: [(sound: Sound, start: Double)] = []
    private var still = 1.0
    public private(set) var heard = 0.0

    public init() {}

    public mutating func add(_ sound: Sound, seconds: Double, loud: Bool) {
        still = loud ? 0 : still + seconds
        guard still < 0.5 else { return }
        parts.append((sound, heard))
        heard += seconds
        parts.removeFirst(parts.prefix { heard - $0.start > 12 }.count)
    }

    /// Tiếng từ mốc này, và giây bắt đầu thật của nó, vì tiếng cũ quá thì đã bỏ.
    public func since(_ mark: Double) -> (sounds: [Sound], start: Double) {
        let after = parts.filter { $0.start >= mark }
        return (after.map(\.sound), after.first?.start ?? heard)
    }
}

/// Ngôn ngữ hơn hẳn các ngôn ngữ còn lại, nil nếu chưa đủ chắc để chọn.
public func spokenLanguage(_ trials: [Trial]) -> String? {
    let sorted = trials.sorted { $0.score > $1.score }
    guard let best = sorted.first, best.score >= 0.6, best.score - (sorted.dropFirst().first?.score ?? 0) >= 0.2 else { return nil }
    return best.code
}
