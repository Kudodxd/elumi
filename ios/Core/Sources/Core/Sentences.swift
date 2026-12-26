// Chia lời chép được thành từng câu để hiện. Chuyển từ man_dich/speech/session.py.
import Foundation

private let stops = Set<Character>("。！？!?…，、；;：:,.")
private let ends = Set<Character>("。！？!?.")

/// Vị trí ngay sau dấu câu cuối cùng trong text[..<end]; 0 nếu không có.
private func lastStop(_ text: [Character], _ end: Int, _ stops: Set<Character> = stops) -> Int {
    for i in stride(from: end, to: 0, by: -1) where stops.contains(text[i - 1]) {
        let inside = ".,:".contains(text[i - 1]) && i < text.count && !text[i].isWhitespace  // như 3.5 hay 10:30
        if !inside { return i }
    }
    return 0
}

private func commonPrefix(_ a: [Character], _ b: [Character]) -> Int { zip(a, b).prefix { $0 == $1 }.count }

private func strip(_ text: ArraySlice<Character>) -> [Character] {
    Array(text.drop(while: \.isWhitespace).reversed().drop(while: \.isWhitespace).reversed())
}

private func withoutStops(_ text: [Character]) -> [Character] {
    Array(text.reversed().drop { stops.contains($0) || $0 == " " }.reversed())
}

/// Phần của text nằm sau said. Chép lại thì chữ có thể hơi khác, nên tìm chỗ khớp nhất.
private func after(_ said: [Character], _ text: [Character]) -> [Character] {
    var row = Array(0...text.count)
    for (i, a) in said.enumerated() {
        let last = row
        row = [i + 1]
        for (j, b) in text.enumerated() { row.append(min(last[j + 1] + 1, row[j] + 1, last[j] + (a == b ? 0 : 1))) }
    }
    return Array(text[row.firstIndex(of: row.min()!)!...].drop { stops.contains($0) || $0 == " " })
}

/// Bề rộng khi hiện ra: chữ Hán, kana và hangul rộng gấp đôi chữ Latin.
private func width(_ text: ArraySlice<Character>) -> Int {
    text.reduce(0) { sum, c in
        let v = c.unicodeScalars.first!.value
        return sum + ((0x1100...0x115F).contains(v) || (0x2E80...0xA4CF).contains(v) || (0xAC00...0xD7A3).contains(v)
            || (0xF900...0xFAFF).contains(v) || (0xFF00...0xFF60).contains(v) || (0x20000...0x3FFFF).contains(v) ? 2 : 1)
    }
}

/// Tiếng được chép theo từng đoạn, mà chỗ cắt đoạn có thể rơi vào giữa ý. Vì thế câu đang hiện được nối
/// qua các đoạn. Nó chỉ khép lại khi người nói ngừng hẳn, hoặc ở dấu câu khi đã đủ dài.
public struct Sentences {
    private let long = 60, tooLong = 160  // đủ dài để khép ở dấu hết câu, ở dấu câu bất kỳ
    private var open: [Character] = []    // phần của câu này nằm ở các đoạn trước
    private var said: [Character] = []    // phần của đoạn này đã thuộc về các câu trước
    private var last: [Character] = []    // câu đang hiện ở lần chép trước
    public private(set) var settled = ""  // phần đầu câu đã chắc, cắt tại dấu câu

    public init() {}

    /// Không có câu nào đang mở.
    public var isEmpty: Bool { last.isEmpty }

    /// Đoạn đang nói vừa được chép lại: (câu vừa khép, phần còn lại đang nói dở).
    public mutating func grow(_ draft: String) -> (closed: String, live: String) {
        let text = withoutStops(Array(draft))  // chưa nói hết mà đã có dấu chấm thì chưa tin được
        let now = joined(open, after(said, text))
        let same = commonPrefix(last, now)
        let end = close(now, same)
        settled = end > 0 ? "" : String(strip(now[..<lastStop(now, same)]))
        last = strip(now[end...])
        if end >= max(1, open.count) {
            (open, said) = ([], Array(text[..<(text.count - last.count)]))
        } else {
            open = strip(open[end...])
        }
        return (String(strip(now[..<end])), String(last))
    }

    /// Đoạn này đã nói xong. goesOn: người ta vẫn đang nói tiếp.
    public mutating func finish(_ draft: String, goesOn: Bool) -> (closed: String, live: String) {
        let now = joined(open, after(said, Array(draft)))
        said = []
        var end = goesOn ? close(now, now.count) : now.count
        if end == 0 && width(now[...]) >= tooLong { end = now.count }
        open = strip(now[end...])
        last = open
        settled = String(strip(open[..<lastStop(open, open.count)]))
        return (String(strip(now[..<end])), String(open))
    }

    private func joined(_ a: [Character], _ b: [Character]) -> [Character] { Array(joinText([String(a), String(b)])) }

    /// Chỗ khép câu trong phần đã chắc; 0 là chưa khép.
    private func close(_ now: [Character], _ sure: Int) -> Int {
        let end = lastStop(now, sure, ends)
        if width(now[..<end]) >= long { return end }
        return width(now[..<sure]) >= tooLong ? lastStop(now, sure) : 0
    }
}

/// Bản dịch dài dần của một câu đang nói. Ý nào lời gốc đã chắc thì hiện ngay cả bản dịch; phần sau đó chỉ hiện
/// chỗ mà hai lần dịch liền nhau đều giống nhau. Phần đã hiện thì lần sau viết tiếp chứ không viết lại.
public struct Growing {
    public let number: Int
    public private(set) var source = "", result = "", shown = ""  // lần dịch gần nhất, và phần đang hiện
    private var steps: [(said: String, shown: String)] = [("", "")]
    private var settled = ""  // phần lời gốc đã chắc được dịch riêng gần nhất

    public init(number: Int = 0) { self.number = number }

    /// Ghi lại một lần dịch; trả về có thêm chữ để hiện hay không. settled: lời gốc đã chắc, hiện hết.
    public mutating func add(_ source: String, _ result: String, settled: Bool = false) -> Bool {
        if settled { (self.settled, self.source, self.result) = (source, source, result) }
        let (old, new) = (Array(self.result), Array(result))
        var same = commonPrefix(old, new)
        func splits(_ t: [Character]) -> Bool { same < t.count && isWord(t[same - 1]) && isWord(t[same]) }
        while same > 0 && (splits(old) || splits(new)) { same -= 1 }  // đừng cắt giữa một từ
        let sure = String(withoutStops(Array(new[..<same])))
        let longer = sure.count > shown.count
        if longer {
            shown = sure
            let (a, b) = (Array(self.source), Array(source))
            steps.append((String(a[..<commonPrefix(a, b)]), sure))
        }
        (self.source, self.result) = (source, result)
        return longer
    }

    /// Phần đã hiện còn dùng được cho câu này. Lời chép đổi ở giữa thì chỉ giữ tới chỗ đó.
    public func begin(_ source: String) -> String {
        let text = normalize(source)
        return steps.last { text.hasPrefix(normalize($0.said)) }!.shown
    }

    /// Phần đầu đã chắc của câu này có cần dịch riêng để hiện ngay không.
    public func behind(_ settled: String, _ source: String) -> Bool {
        !settled.isEmpty && settled != self.settled && begin(settled) == begin(source)
    }

    private func isWord(_ c: Character) -> Bool { c.unicodeScalars.first.map(isAlnum) ?? false }
}
