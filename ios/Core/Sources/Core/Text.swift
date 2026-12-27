// Ghép dòng và so sánh chữ đọc được. Chuyển từ man_dich/textutil.py, giữ nguyên các ngưỡng.
import Foundation

public struct Box: Equatable, Comparable, Sendable {
    public var x0, y0, x1, y1: Double
    public init(_ x0: Double, _ y0: Double, _ x1: Double, _ y1: Double) {
        (self.x0, self.y0, self.x1, self.y1) = (x0, y0, x1, y1)
    }
    public static func < (a: Box, b: Box) -> Bool {
        a.x0 != b.x0 ? a.x0 < b.x0 : a.y0 != b.y0 ? a.y0 < b.y0 : a.x1 != b.x1 ? a.x1 < b.x1 : a.y1 < b.y1
    }
    public var height: Double { y1 - y0 }
    var middle: Double { (x0 + x1) / 2 }
    func union(_ b: Box) -> Box { Box(min(x0, b.x0), min(y0, b.y0), max(x1, b.x1), max(y1, b.y1)) }
}

public struct Line: Sendable {
    public var text: String
    public var box: Box
    public var score: Double
    public init(_ text: String, _ box: Box, _ score: Double = 1) { (self.text, self.box, self.score) = (text, box, score) }
}

/// Chữ Hán, kana và dấu câu toàn bề rộng: ghép dòng không cần dấu cách.
private func noSpaceScript(_ c: Unicode.Scalar) -> Bool {
    switch c.value {
    case 0x3000...0x30FF, 0x3400...0x4DBF, 0x4E00...0x9FFF, 0xF900...0xFAFF, 0xFF00...0xFFEF, 0x20000...0x3FFFF: true
    default: false
    }
}

public func joinText(_ parts: [String]) -> String {
    var out = ""
    for part in parts.map({ $0.trimmingCharacters(in: .whitespacesAndNewlines) }) where !part.isEmpty {
        if let a = out.unicodeScalars.last, let b = part.unicodeScalars.first, !noSpaceScript(a), !noSpaceScript(b) {
            out += " "
        }
        out += part
    }
    return out
}

/// Tỉ lệ chồng nhau theo chiều dọc, tính trên khung thấp hơn.
public func vOverlap(_ a: Box, _ b: Box) -> Double {
    max(0, min(a.y1, b.y1) - max(a.y0, b.y0)) / max(1e-6, min(a.height, b.height))
}

/// Nối các khung nằm trên cùng một hàng và cách nhau ít.
func mergeRows(_ boxes: [Box], _ gap: Double) -> [Box] {
    var merged: [Box] = []
    for b in boxes.sorted() {
        if let i = merged.firstIndex(where: { vOverlap(b, $0) > 0.6 && b.x0 - $0.x1 < gap * min(b.height, $0.height) }) {
            merged[i] = merged[i].union(b)
        } else {
            merged.append(b)
        }
    }
    return merged.sorted { ($0.y0, $0.x0) < ($1.y0, $1.x0) }
}

public func linesToText(_ lines: [Line]) -> String {
    var rows: [[Line]] = []
    for line in lines.sorted(by: { $0.box.y0 + $0.box.y1 < $1.box.y0 + $1.box.y1 }) {
        if let ref = rows.last?.first, vOverlap(ref.box, line.box) > 0.5 {
            rows[rows.count - 1].append(line)
        } else {
            rows.append([line])
        }
    }
    return joinText(rows.flatMap { $0.sorted { $0.box.x0 < $1.box.x0 } }.map(\.text))
}

/// Gom các dòng xếp chồng sát nhau, cùng cỡ chữ và cùng cột thành một đoạn, để dịch chung cho đủ ngữ cảnh.
public func groupBlocks(_ lines: [Line]) -> [(text: String, box: Box, lineHeight: Double)] {
    var groups: [[Line]] = []
    for line in lines.sorted(by: { ($0.box.y0, $0.box.x0) < ($1.box.y0, $1.box.x0) }) {
        let b = line.box
        let i = groups.firstIndex { group in
            let a = group.last!.box, h = (a.height + b.height) / 2, gap = b.y0 - a.y1
            return max(a.height, b.height) <= 1.35 * min(a.height, b.height) && gap > -0.4 * h && gap < 0.5 * h
                && min(a.x1, b.x1) - max(a.x0, b.x0) > 0.3 * min(a.x1 - a.x0, b.x1 - b.x0)
        }
        if let i { groups[i].append(line) } else { groups.append([line]) }
    }
    return groups.map { g in
        (joinText(g.map(\.text)), g.dropFirst().reduce(g[0].box) { $0.union($1.box) }, g.reduce(0) { $0 + $1.box.height } / Double(g.count))
    }
}

public func isAlnum(_ c: Unicode.Scalar) -> Bool {
    switch c.properties.generalCategory {
    case .uppercaseLetter, .lowercaseLetter, .titlecaseLetter, .modifierLetter, .otherLetter,
         .decimalNumber, .letterNumber, .otherNumber: true
    default: false
    }
}

private func folded(_ text: String) -> String {
    text.precomposedStringWithCompatibilityMapping.lowercased().replacingOccurrences(of: "ß", with: "ss")
}

/// Khoá so sánh: bỏ dấu cách và dấu câu vì OCR hay đọc chúng không đều.
/// Giữ lại dấu hỏi vì nó đổi nghĩa câu.
public func normalize(_ text: String) -> String {
    String(String.UnicodeScalarView(folded(text).unicodeScalars.filter { isAlnum($0) || $0 == "?" }))
}

/// Dòng chỉ có số và dấu, hoặc có đúng một chữ Latinh hay một nét ngang: thường là đồng hồ, bảng số hay nét vẽ trong cảnh
/// phim bị đọc thành chữ.
public func isStray(_ line: String) -> Bool {
    let letters = line.filter(\.isLetter)
    return letters.isEmpty || letters.count == 1 && (letters.first!.isASCII || "一二".contains(letters))
}

/// Khoá bộ nhớ đệm: chỉ gộp khác biệt về dấu cách, không gộp gì đổi nghĩa.
public func cacheKey(_ text: String) -> String {
    text.precomposedStringWithCompatibilityMapping.split(whereSeparator: \.isWhitespace).joined(separator: " ")
}

/// Các khúc giống nhau của hai dãy, tìm như difflib của Python: (vị trí trong a, trong b, độ dài).
private func matchingBlocks<T: Hashable>(_ a: [T], _ b: [T]) -> [(Int, Int, Int)] {
    var places: [T: [Int]] = [:]
    for (j, x) in b.enumerated() { places[x, default: []].append(j) }
    var found: [(Int, Int, Int)] = []
    var todo = [(0, a.count, 0, b.count)]
    while let (alo, ahi, blo, bhi) = todo.popLast() {
        var best = (alo, blo, 0)
        var lengths: [Int: Int] = [:]
        for i in alo..<ahi {
            var now: [Int: Int] = [:]
            for j in places[a[i]] ?? [] where j >= blo && j < bhi {
                let k = (lengths[j - 1] ?? 0) + 1
                now[j] = k
                if k > best.2 { best = (i - k + 1, j - k + 1, k) }
            }
            lengths = now
        }
        guard best.2 > 0 else { continue }
        found.append(best)
        todo.append((alo, best.0, blo, best.1))
        todo.append((best.0 + best.2, ahi, best.1 + best.2, bhi))
    }
    return found.sorted { $0 < $1 }
}

func similarity(_ a: String, _ b: String) -> Double {
    let (x, y) = (Array(a.unicodeScalars), Array(b.unicodeScalars))
    if x.isEmpty && y.isEmpty { return 1 }
    return 2 * Double(matchingBlocks(x, y).reduce(0) { $0 + $1.2 }) / Double(x.count + y.count)
}

private func regex(_ pattern: String) -> NSRegularExpression { try! NSRegularExpression(pattern: pattern) }
private func findAll(_ r: NSRegularExpression, _ text: String) -> [String] {
    r.matches(in: text, range: NSRange(text.startIndex..., in: text)).map { String(text[Range($0.range, in: text)!]) }
}

private let digits = regex(#"\d+"#)
private let negation = regex(
    #"\b(?:not|no|never|none|cannot|non|ne|pas|jamais|nunca|nein|nicht|kein\w*|không|chưa|chẳng|đừng)\b|n't\b"#
        + "|[不没沒別别无無未非勿]|ない|なく|なか|ません|ずに|안|않|못|없")
// Chữ Hán chỉ số, ngôi xưng và phương hướng: đổi một chữ là đổi nghĩa.
private let keyHan = regex("[一二两三四五六七八九十百千万億亿半我你您他她它咱私僕俺君彼上下左右前后後来來去男女父母]")

/// Những thứ nhỏ nhưng đổi nghĩa: con số, dấu hỏi, từ phủ định, ngôi xưng.
private func meaningMarks(_ text: String) -> [String] {
    let t = folded(text).replacingOccurrences(of: "’", with: "'")
    return findAll(digits, t) + [t.contains("?") ? "?" : "", String(findAll(negation, t).count)] + findAll(keyHan, t)
}

// Các chữ OCR hay đọc lẫn vì hình gần như nhau.
private let lookalike = Dictionary(uniqueKeysWithValues: zip(
    "ilj|!oヘベペリぁぃぅぇぉっゃゅょァィゥェォッャュョぱぴぷぺぽパピプポ".unicodeScalars,
    "11111oへべべりあいうえおつやゆよアイウエオツヤユヨばびぶべぼバビブボ".unicodeScalars))

private func foldLooks(_ text: String) -> String {
    let bare = text.decomposedStringWithCanonicalMapping.unicodeScalars.filter { !(0x300...0x36F).contains($0.value) }
    let same = String(String.UnicodeScalarView(bare)).precomposedStringWithCanonicalMapping.unicodeScalars
        .map { lookalike[$0] ?? $0 }
    return String(String.UnicodeScalarView(same)).replacingOccurrences(of: "rn", with: "m")
        .replacingOccurrences(of: "vv", with: "w").replacingOccurrences(of: "c1", with: "d")
}

private let words = regex(#"[\w&&[^\u3040-\u30ff\u3400-\u9fff\uac00-\ud7a3]]+|\w"#)

/// Mọi chỗ khác nhau đều giống lỗi đọc chữ, không phải từ khác.
private func onlyMisreads(_ old: String, _ new: String) -> Bool {
    let (a, b) = (findAll(words, foldLooks(folded(old))), findAll(words, foldLooks(folded(new))))
    var (i, j) = (0, 0)
    for (ai, bj, n) in matchingBlocks(a, b) + [(a.count, b.count, 0)] {
        let (x, y) = (a[i..<ai].joined(), b[j..<bj].joined())
        (i, j) = (ai + n, bj + n)
        if x == y { continue }  // giống nhau, hoặc chỉ khác chỗ cách từ
        let (p, q) = (Array(x.unicodeScalars), Array(y.unicodeScalars))
        if p.count == 1, q.count == 1, (p + q).allSatisfy({ (0x3400...0x9FFF).contains($0.value) }) { continue }
        if min(p.count, q.count) < 6 || !(p + q).allSatisfy(\.isASCII) || similarity(x, y) < 0.8 { return false }
    }
    return true
}

public enum Change: String { case same, wobble, near, change }

/// So hai lần đọc.
///
/// same: chỉ khác dấu câu, dấu cách. wobble: OCR đọc chập chờn cùng một câu, không dịch lại.
/// near: khác một ít, chưa chắc là câu mới. change: câu khác.
public func compare(_ old: String, _ new: String) -> Change {
    let (a, b) = (normalize(old), normalize(new))
    let (p, q) = (a.unicodeScalars.count, b.unicodeScalars.count)
    if a == b && findAll(digits, old) == findAll(digits, new) { return .same }
    if min(p, q) < 10 || meaningMarks(old) != meaningMarks(new) { return .change }
    if b.unicodeScalars.starts(with: a.unicodeScalars) && q - p >= 2 { return .change }  // phụ đề tự động đang dài thêm
    let ratio = similarity(a, b)
    if ratio >= 0.9 && onlyMisreads(old, new) { return .wobble }
    return ratio >= 0.8 ? .near : .change
}

public func looksComplete(_ text: String) -> Bool {
    let bare = text.reversed().drop { "\"'”’」』）) ".contains($0) }
    return bare.first.map { ".!?。！？".contains($0) } ?? false
}

/// Quyết định khi nào phụ đề thật sự đã đổi.
///
/// feed() trả về câu mới cần dịch, "" khi phụ đề biến mất, hoặc nil khi không có gì đổi. Câu mới phải
/// đọc ra giống nhau vài lần liền mới được nhận; OCR đọc chập chờn cùng một câu dài thì bỏ qua hẳn.
public struct SubtitleTracker {
    private let stable = 2, nearStable = 3, partStable = 6, blank = 2, maxWait = 8
    private var current = "", candidate = ""
    private var blankCount = 0, count = 0, waited = 0

    public init() {}

    /// Vừa thấy dấu hiệu đổi và đang chờ xác nhận: nên đọc lại sớm.
    public var settling: Bool { count > 0 || blankCount > 0 }

    private mutating func resetCandidate() { (candidate, count, waited) = ("", 0, 0) }

    /// sure: OCR đọc chắc chắn và câu đã trọn, không cần đọc lại lần nữa.
    public mutating func feed(_ text: String, sure: Bool = false) -> String? {
        let key = normalize(text), known = normalize(current)
        if key.allSatisfy({ $0 == "?" }) {
            resetCandidate()
            if current.isEmpty { return nil }
            blankCount += 1
            if blankCount < blank { return nil }
            (current, blankCount) = ("", 0)
            return ""
        }
        blankCount = 0
        let kind = current.isEmpty ? .change : compare(current, text)
        if kind == .same || kind == .wobble {
            resetCandidate()
            return nil
        }
        // Câu ngắn khác một chữ vẫn là câu mới, chỉ cần đọc lại cho chắc hơn.
        let close = kind == .near || !current.isEmpty && similarity(known, key) >= 0.8
        let again = candidate.isEmpty ? .change : compare(candidate, text)
        count = again == .same || again == .wobble && !close ? count + 1 : 1
        candidate = text
        waited = close ? 0 : waited + 1
        // Chỉ còn một phần của câu đang hiện: thường là đọc sót trong chốc lát, nên phải thấy lâu hơn mới tin.
        let part = !current.isEmpty && known.contains(key)
        let needed = part ? partStable : close ? nearStable : sure ? 1 : stable
        guard count >= needed || waited >= maxWait else { return nil }
        current = text
        resetCandidate()
        return text.trimmingCharacters(in: .whitespacesAndNewlines)
    }
}
