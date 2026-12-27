// Phân biệt phụ đề với chữ của trang web quanh video. Bản Mac không cần, vì ở đó người dùng kéo chọn vùng ngay
// trên video.

/// Chữ của trang đứng yên tuyệt đối, hình trong video đổi liên tục, còn phụ đề thì hiện ra từng câu.
public struct VideoArea {
    public private(set) var box: Box?  // theo tỉ lệ 0…1 của màn hình
    private var before: [UInt8] = [], columns = 0, rows = 0
    private var heat: [Double] = []  // ô nào hay đổi thì nóng
    private var age: [Int] = []      // ô đã đứng yên mấy lần xem; never là chưa đổi lần nào
    private let never = Int.max / 2
    private var next = Box(0, 0, 0, 0), agreed = 0
    private var looks = 0, standing: [(line: Box, since: Int, last: Int)] = []  // các dòng chữ ở ngoài khung, thấy từ lần xem nào

    public init() {}

    /// bgr: ảnh cả màn hình đã thu nhỏ, đưa vào đều đặn khoảng 4 lần mỗi giây. own: màu nền của khung phụ đề Elumi.
    public mutating func feed(_ bgr: [UInt8], width: Int, height: Int, own: (red: Int, green: Int, blue: Int)) {
        defer { before = bgr }
        looks += 1
        guard before.count == bgr.count, (columns, rows) == (width / 2, height / 2) else {
            (columns, rows, box, agreed) = (width / 2, height / 2, nil, 0)
            heat = [Double](repeating: 0, count: columns * rows)
            age = [Int](repeating: never, count: columns * rows)
            return
        }
        // Chữ trong khung của Elumi cũng đổi luôn, nên bỏ qua cả khung đó.
        var mine = (x0: columns, y0: rows, x1: -1, y1: -1), count = 0
        for y in 0..<rows {
            for x in 0..<columns {
                let p = (y * 2 * width + x * 2) * 3
                if abs(Int(bgr[p]) - own.blue) <= 12 && abs(Int(bgr[p + 1]) - own.green) <= 12 && abs(Int(bgr[p + 2]) - own.red) <= 12 {
                    mine = (min(mine.x0, x), min(mine.y0, y), max(mine.x1, x), max(mine.y1, y))
                    count += 1
                }
            }
        }
        let hidden = count * 100 > columns * rows
        var hottest = 0.0
        for y in 0..<rows {
            for x in 0..<columns {
                var moved = false
                if !(hidden && x >= mine.x0 && x <= mine.x1 && y >= mine.y0 && y <= mine.y1) {
                    for (dx, dy) in [(0, 0), (1, 0), (0, 1), (1, 1)] {
                        let p = ((y * 2 + dy) * width + x * 2 + dx) * 3 + 1
                        if abs(Int(bgr[p]) - Int(before[p])) > 8 { moved = true }
                    }
                }
                let i = y * columns + x
                heat[i] = heat[i] * 0.95 + (moved ? 1 : 0)
                age[i] = moved ? 0 : min(never, age[i] + 1)
                hottest = max(hottest, heat[i])
            }
        }
        guard var found = largest(over: max(1.5, hottest * 0.12)) else { return }
        // Phim có dải đen ở dưới thì phụ đề hay nằm trong dải đó.
        while found.y1 + 1 < rows, dark(bgr, width, row: found.y1 + 1, found.x0...found.x1) { found.y1 += 1 }
        let new = Box(Double(found.x0) / Double(columns), Double(found.y0) / Double(rows),
                      Double(found.x1 + 1) / Double(columns), Double(found.y1 + 1) / Double(rows))
        // Chỉ đổi khi 3 giây liền cùng thấy một khung khác hẳn, để không giật theo từng cảnh hay lúc cuộn trang.
        agreed = near(new, next) ? agreed + 1 : 0
        next = new
        if agreed >= (box == nil ? 3 : 12), box.map({ !near(new, $0) }) ?? true { box = new }
    }

    /// Dòng chữ này có thể là phụ đề không: nó vừa hiện ra trong video, hoặc hiện ra một mình ở ngoài phần hình đang
    /// chuyển động. Chữ của trang thì chưa đổi lần nào, hoặc đổi cùng lúc với cả trang (vừa tải, vừa cuộn), hoặc đã nằm
    /// yên một chỗ quá 6 giây, dù màu nền có đổi theo phim như ở tiêu đề của YouTube nền tối.
    public mutating func maybeSubtitle(_ line: Box) -> Bool {
        let x = Int(line.x0 * Double(columns))...min(columns - 1, Int(line.x1 * Double(columns)))
        let y = Int(line.y0 * Double(rows))...min(rows - 1, Int(line.y1 * Double(rows)))
        let ages = y.flatMap { v in x.map { age[v * columns + $0] } }.sorted(), changed = ages[ages.count * 2 / 5]
        let area = box, inside = { (u: Double, v: Double) in area.map { u >= $0.x0 && u <= $0.x1 && v >= $0.y0 && v <= $0.y1 } ?? false }
        let within = inside((line.x0 + line.x1) / 2, (line.y0 + line.y1) / 2)
        if box != nil && !within {
            standing.removeAll { looks - $0.last > 12 }
            if let i = standing.firstIndex(where: { near(line, $0.line, 0.01) }) {
                standing[i].last = looks
                if looks - standing[i].since > 24 { return false }
            } else { standing.append((line, looks, looks)) }
        }
        if changed >= never { return false }
        // Hình ngay dưới chữ đang chạy thì là video. Trong khung thì chờ thêm chút, vì vừa thoát toàn màn hình thì khung
        // cũ còn trùm lên cả trang.
        if changed < (within ? 6 : 1) { return true }
        var together = 0
        for i in age.indices where abs(age[i] - changed) <= 1 {
            if within || !inside((Double(i % columns) + 0.5) / Double(columns), (Double(i / columns) + 0.5) / Double(rows)) { together += 1 }
        }
        return together * 12 < age.count
    }

    private func near(_ a: Box, _ b: Box, _ apart: Double = 0.03) -> Bool {
        max(abs(a.x0 - b.x0), abs(a.y0 - b.y0), abs(a.x1 - b.x1), abs(a.y1 - b.y1)) < apart
    }

    private func dark(_ bgr: [UInt8], _ width: Int, row: Int, _ columns: ClosedRange<Int>) -> Bool {
        columns.count { bgr[(row * 2 * width + $0 * 2) * 3 + 1] < 8 } * 10 > columns.count * 7
    }

    /// Khung quanh cụm ô nóng lớn nhất. Hai ô cách nhau dưới 3 ô coi là liền nhau.
    private func largest(over limit: Double) -> (x0: Int, y0: Int, x1: Int, y1: Int)? {
        var left = heat.indices.map { heat[$0] > limit && age[$0] <= 3 }, best: (x0: Int, y0: Int, x1: Int, y1: Int)?, most = 0
        for start in left.indices where left[start] {
            left[start] = false
            var queue = [start], at = 0, area = (x0: columns, y0: rows, x1: 0, y1: 0)
            while at < queue.count {
                let (x, y) = (queue[at] % columns, queue[at] / columns)
                at += 1
                area = (min(area.x0, x), min(area.y0, y), max(area.x1, x), max(area.y1, y))
                for v in max(0, y - 3)...min(rows - 1, y + 3) {
                    for u in max(0, x - 3)...min(columns - 1, x + 3) where left[v * columns + u] {
                        left[v * columns + u] = false
                        queue.append(v * columns + u)
                    }
                }
            }
            if queue.count > most { (best, most) = (area, queue.count) }
        }
        guard let best, (best.x1 - best.x0) * (best.y1 - best.y0) * 20 > columns * rows else { return nil }
        return best
    }
}
