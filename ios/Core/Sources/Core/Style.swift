// Học kiểu phụ đề để bỏ chữ có sẵn trong cảnh phim. Chuyển từ man_dich/style.py; lý do của từng
// ngưỡng nằm ở đó.

private func union(_ boxes: [Box]) -> Box { boxes.dropFirst().reduce(boxes[0]) { $0.union($1) } }

public struct SubtitleStyle {
    private let samplesKept = 12, enough = 3, remember = 8
    private var samples: [[Box]] = []
    private var frame: [Box] = []
    private var scene: [(box: Box, age: Int)] = []
    private var beside: [(box: Box, block: Box, age: Int)] = []
    private(set) var known: (centre: Double, size: Double, bottom: Double)?

    public init() {}

    /// Chọn các khung thuộc phụ đề trong những khung chữ dò được.
    public mutating func select(_ boxes: [Box], gap: Double) -> [Box] {
        frame = mergeRows(boxes, gap)
        guard let known, !frame.isEmpty else { return frame }
        var chosen = match(frame, known)
        if !chosen.isEmpty { chosen += otherLines(chosen, known.size) }
        var rest = frame.filter { !chosen.contains($0) }
        if chosen.isEmpty { rest = rest.filter { b in scene.contains { same(b, $0.box) } } }
        scene = rest.map { ($0, 0) } + scene.filter { old in
            old.age < remember && !rest.contains { same(old.box, $0) }
        }.map { ($0.box, $0.age + 1) }
        return frame.filter { !rest.contains($0) }
    }

    /// Những dòng sát phụ đề mà match bỏ ra, nhưng chưa có bằng chứng là chữ của cảnh.
    private mutating func otherLines(_ chosen: [Box], _ size: Double) -> [Box] {
        let block = union(chosen)
        let found = frame.filter { b in
            !chosen.contains(b) && 0.5 < b.height / size && b.height / size < 2
                && max(b.y0 - block.y1, block.y0 - b.y1) < 0.9 * size && vOverlap(b, block) < 0.4
                && min(b.x1, block.x1) - max(b.x0, block.x0) > 0.5 * min(b.x1 - b.x0, block.x1 - block.x0)
        }
        for i in beside.indices { beside[i].age += 1 }
        var keep: [Box] = []
        for b in found {
            let i = beside.firstIndex { same(b, $0.box) } ?? beside.count
            if i == beside.count { beside.append((b, block, 0)) }
            beside[i].age = 0
            if same(block, beside[i].block, 1.5) { keep.append(b) }  // vẫn là câu phụ đề lúc mới thấy nó
        }
        beside.removeAll { $0.age > remember }
        return keep
    }

    /// Cùng một chữ của cảnh, cho phép trôi nhẹ. Câu phụ đề khác thì bề rộng khác.
    private func same(_ a: Box, _ b: Box, _ slack: Double = 0.5) -> Bool {
        max(abs(a.x0 - b.x0), abs(a.y0 - b.y0), abs(a.x1 - b.x1), abs(a.y1 - b.y1)) < slack * b.height
    }

    /// Gọi khi vừa nhận một câu mới; dùng các khung của lần đọc gần nhất.
    public mutating func learn() {
        if frame.isEmpty { return }
        samples = (samples + [frame]).suffix(samplesKept)
        var best: [Box] = []
        for ref in samples.joined() {
            let h = ref.height
            let alike = samples.compactMap { frame in
                frame.filter {
                    abs($0.middle - ref.middle) < 0.5 * h && abs($0.y1 - ref.y1) < 0.5 * h
                        && 0.75 < $0.height / h && $0.height / h < 1.33
                }.max { $0.x1 - $0.x0 < $1.x1 - $1.x0 }
            }
            let widths = Set(alike.map { (($0.x1 - $0.x0) / h).rounded(.toNearestOrEven) })
            if widths.count >= enough && alike.count > best.count { best = alike }
        }
        if !best.isEmpty && best.count * 2 >= samples.count {
            let mid = { (values: [Double]) in values.sorted()[best.count / 2] }
            known = (mid(best.map(\.middle)), mid(best.map(\.height)), mid(best.map(\.y1)))
        }
    }

    private func match(_ boxes: [Box], _ known: (centre: Double, size: Double, bottom: Double)) -> [Box] {
        let size = known.size
        var rows: [[Box]] = []
        for b in boxes.filter({ 0.65 < $0.height / size && $0.height / size < 1.5 }).sorted(by: { $0.y0 + $0.y1 < $1.y0 + $1.y1 }) {
            if let last = rows.last, vOverlap(union(last), b) > 0.6 {
                rows[rows.count - 1].append(b)
            } else {
                rows.append([b])
            }
        }
        var kept: [[Box]] = [], aside: [[Box]] = []
        for row in rows.map({ $0.sorted() }) {
            var good: [[Box]] = []
            for i in row.indices {
                for j in i..<row.count {
                    let run = Array(row[i...j])
                    if zip(run, run.dropFirst()).allSatisfy({ $1.x0 - $0.x1 < 6 * size })
                        && abs(union(run).middle - known.centre) < 0.7 * size { good.append(run) }
                }
            }
            // Cụm nhỏ nhất đã cân giữa: nhãn đối xứng hai bên không bị tính chung.
            if let run = good.min(by: { $0.count < $1.count }) { kept.append(run) } else { aside.append(row) }
        }
        // Hai người nói, mỗi người một dòng căn trái: dòng dài cân giữa, dòng ngắn thẳng lề với nó.
        let centred = kept
        for a in aside {
            for k in centred where abs(a[0].x0 - k[0].x0) < 0.5 * size
                && max(union(a).y0 - union(k).y1, union(k).y0 - union(a).y1) < 0.9 * size { kept.append(a) }
        }
        // Các dòng liền nhau thành một khối; lấy khối nằm gần chỗ phụ đề hay hiện nhất.
        var blocks: [[Box]] = []
        for row in kept.sorted(by: { union($0).y0 < union($1).y0 }) {
            if let last = blocks.last, union(row).y0 - union(last).y1 < 0.9 * size {
                blocks[blocks.count - 1] += row
            } else {
                blocks.append(row)
            }
        }
        return blocks.min { abs(union($0).y1 - known.bottom) < abs(union($1).y1 - known.bottom) } ?? []
    }
}
