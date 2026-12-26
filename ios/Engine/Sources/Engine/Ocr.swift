// Đọc chữ bằng đúng hai model PP-OCRv6 mà bản Mac dùng (qua RapidOCR), chạy bằng CPU.
// Phụ đề luôn nằm ngang, nên khung chữ ở đây là khung thẳng, không xét chữ nghiêng.
import CNet
import Core
import Foundation

/// Ảnh BGR, 3 byte một điểm.
public struct Bitmap: Sendable {
    public let width, height: Int
    public var data: [UInt8]
    public init(width: Int, height: Int, data: [UInt8]) { (self.width, self.height, self.data) = (width, height, data) }

    /// Phóng phần `area` về cỡ mới, thành số thực trong khoảng -1…1 xếp theo từng kênh màu.
    /// `stride` rộng hơn `w` thì phần thừa bên phải để bằng 0.
    func planes(_ area: (x: Int, y: Int, w: Int, h: Int), w: Int, h: Int, stride: Int) -> [Float] {
        var out = [Float](repeating: 0, count: 3 * h * stride)
        func steps(_ n: Int, _ size: Int, _ start: Int) -> [(Int, Int, Float)] {
            (0..<n).map { i in
                let at = max(0, (Float(i) + 0.5) * Float(size) / Float(n) - 0.5)
                let low = min(Int(at), size - 1)
                return (start + low, start + min(low + 1, size - 1), low == size - 1 ? 0 : at - Float(low))
            }
        }
        let (xs, ys) = (steps(w, area.w, area.x), steps(h, area.h, area.y))
        data.withUnsafeBufferPointer { src in
            out.withUnsafeMutableBufferPointer { dst in
                for (row, (y0, y1, fy)) in ys.enumerated() {
                    let (top, bottom) = (y0 * width, y1 * width)
                    for (column, (x0, x1, fx)) in xs.enumerated() {
                        for c in 0..<3 {
                            let a = Float(src[(top + x0) * 3 + c]), b = Float(src[(top + x1) * 3 + c])
                            let d = Float(src[(bottom + x0) * 3 + c]), e = Float(src[(bottom + x1) * 3 + c])
                            let upper = a + (b - a) * fx, lower = d + (e - d) * fx
                            dst[(c * h + row) * stride + column] = (upper + (lower - upper) * fy) / 127.5 - 1
                        }
                    }
                }
            }
        }
        return out
    }

    /// Màu nền quanh khung chữ: trung vị của viền ngoài. Để nhận ra chữ do chính Elumi vẽ.
    public func edgeColour(_ b: Box) -> (blue: Int, green: Int, red: Int) {
        let (x0, x1) = (max(0, Int(b.x0) - 3), min(width - 1, Int(b.x1) + 3))
        let (y0, y1) = (max(0, Int(b.y0) - 3), min(height - 1, Int(b.y1) + 3))
        let points = (x0...x1).flatMap { [(y0, $0), (y1, $0)] } + (y0...y1).flatMap { [($0, x0), ($0, x1)] }
        let median = { (c: Int) in Int(points.map { data[($0.0 * width + $0.1) * 3 + c] }.sorted()[points.count / 2]) }
        return (median(0), median(1), median(2))
    }
}

extension Bitmap {
    /// Xoay ảnh `quarters` lần 90° theo chiều kim đồng hồ.
    func turned(_ quarters: Int) -> Bitmap {
        if quarters == 0 { return self }
        let (w, h) = quarters == 2 ? (width, height) : (height, width)
        var out = [UInt8](repeating: 0, count: data.count)
        for y in 0..<h {
            for x in 0..<w {
                let (fx, fy) = quarters == 1 ? (y, height - 1 - x) : quarters == 2 ? (width - 1 - x, height - 1 - y) : (width - 1 - y, x)
                let (from, to) = ((fy * width + fx) * 3, (y * w + x) * 3)
                (out[to], out[to + 1], out[to + 2]) = (data[from], data[from + 1], data[from + 2])
            }
        }
        return Bitmap(width: w, height: h, data: out)
    }

    /// Khung `b` nằm ở đâu sau khi xoay ảnh như trên.
    func turned(_ b: Box, _ quarters: Int) -> Box {
        let (w, h) = (Double(width), Double(height))
        return switch quarters {
        case 1: Box(h - b.y1, b.x0, h - b.y0, b.x1)
        case 2: Box(w - b.x1, h - b.y1, w - b.x0, h - b.y0)
        case 3: Box(b.y0, w - b.x1, b.y1, w - b.x0)
        default: b
        }
    }
}

public struct OcrError: Error, CustomStringConvertible {
    public let description: String
}

public final class Ocr {
    /// Màu nền của khung phụ đề Elumi. Chữ nằm trên màu này là chữ của mình, không đọc lại.
    public static let ownBackground = (red: 14, green: 22, blue: 58)

    private let side = 960, minScore = 0.5, pad = 0.5
    private let detector, recognizer: OpaquePointer
    private let characters: [String]

    public init(folder: URL, threads: Int = 2) throws {
        func open(_ name: String) throws -> OpaquePointer {
            guard let net = net_open(folder.appendingPathComponent(name).path, Int32(threads)) else {
                throw OcrError(description: "Không mở được \(name): \(String(cString: net_error()))")
            }
            return net
        }
        detector = try open("PP-OCRv6_det_small.onnx")
        recognizer = try open("PP-OCRv6_rec_small.onnx")
        guard let list = net_metadata(recognizer, "character") else { throw OcrError(description: "Model đọc chữ thiếu bảng chữ.") }
        defer { free(list) }
        characters = [""] + String(cString: list).components(separatedBy: "\n") + [" "]
    }

    deinit {
        net_close(detector)
        net_close(recognizer)
    }

    /// Các dòng chữ trong ảnh. style: kiểu phụ đề đã học, để bỏ chữ của cảnh phim. keep: khung chữ nào đáng đọc.
    public func read(_ image: Bitmap, style: inout SubtitleStyle, keep: (Box) -> Bool = { _ in true }) throws -> [Line] {
        let found = try detect(image).filter { !isOwn(image.edgeColour($0)) && keep($0) }
        let boxes = style.select(found, gap: 1.2)
        return try boxes.compactMap { box in
            let area = padded(box, boxes, image)
            guard area.w >= 4, area.h >= 4 else { return nil }
            let (text, score) = try recognize(image, area)
            return score >= minScore && text.unicodeScalars.contains(where: isAlnum) ? Line(text, box, score) : nil
        }
    }

    /// Phải xoay ảnh thêm mấy lần 90° theo chiều kim đồng hồ thì chữ đứng thẳng: đọc thử các khung chữ to nhất ở cả
    /// bốn hướng, lấy hướng đọc được nhiều chữ chắc chắn nhất. nil nếu ít chữ quá, không đủ để biết.
    public func turnsToUpright(_ image: Bitmap) throws -> Int? {
        let boxes = try detect(image).sorted { ($0.x1 - $0.x0) * $0.height > ($1.x1 - $1.x0) * $1.height }.prefix(8)
        if boxes.isEmpty { return nil }
        let points = try (0..<4).map { quarters in
            let picture = image.turned(quarters)
            return try boxes.map { image.turned($0, quarters) }.filter { $0.x1 - $0.x0 > 1.5 * $0.height }.reduce(0.0) { sum, box in
                let (text, score) = try recognize(picture, padded(box, [], picture))
                return score >= 0.8 ? sum + score * Double(text.unicodeScalars.filter(isAlnum).count) : sum
            }
        }
        let order = points.indices.sorted { points[$0] > points[$1] }
        return points[order[0]] >= 3 && points[order[0]] > 1.5 * points[order[1]] ? order[0] : nil
    }

    private func isOwn(_ c: (blue: Int, green: Int, red: Int)) -> Bool {
        let own = Self.ownBackground
        return max(abs(c.red - own.red), abs(c.green - own.green), abs(c.blue - own.blue)) <= 12
    }

    /// Nới khung sang hai bên nửa chiều cao chữ, không lấn khung bên cạnh: bộ dò hay cắt mất nét đầu dòng.
    private func padded(_ box: Box, _ boxes: [Box], _ image: Bitmap) -> (x: Int, y: Int, w: Int, h: Int) {
        var left = max(0, box.x0 - box.height * pad), right = min(Double(image.width), box.x1 + box.height * pad)
        for other in boxes where other != box && vOverlap(box, other) > 0.3 {
            if other.x1 <= box.x0 { left = max(left, other.x1) } else if other.x0 >= box.x1 { right = min(right, other.x0) }
        }
        let (x0, y0) = (Int(left), Int(max(0, box.y0 - 2)))
        return (x0, y0, Int(right.rounded(.up)) - x0, Int(min(Double(image.height), box.y1 + 2)) - y0)
    }

    private func run(_ net: OpaquePointer, _ input: [Float], _ height: Int, _ width: Int) throws -> NetOutput {
        let out = net_run(net, input, Int64(height), Int64(width))
        if out.data == nil { throw OcrError(description: "Lỗi khi đọc chữ: \(String(cString: net_error()))") }
        return out
    }

    func detect(_ image: Bitmap) throws -> [Box] {
        let ratio = min(1, Double(side) / Double(max(image.width, image.height)))
        let fit = { (n: Int) in Int((Double(Int(Double(n) * ratio)) / 32).rounded(.toNearestOrEven)) * 32 }
        let (w, h) = (fit(image.width), fit(image.height))
        guard w > 0, h > 0 else { return [] }
        let out = try run(detector, image.planes((0, 0, image.width, image.height), w: w, h: h, stride: w), h, w)
        let map = UnsafeBufferPointer(start: out.data, count: w * h)

        // Nối dày thêm một điểm sang phải và xuống dưới, như RapidOCR.
        var mask = [Bool](repeating: false, count: w * h)
        for y in 0..<h {
            for x in 0..<w where map[y * w + x] > 0.3 {
                for (dx, dy) in [(0, 0), (1, 0), (0, 1), (1, 1)] where x + dx < w && y + dy < h {
                    mask[(y + dy) * w + x + dx] = true
                }
            }
        }
        var boxes: [Box] = []
        for start in mask.indices where mask[start] {
            var (x0, y0, x1, y1) = (w, h, 0, 0)
            var todo = [start]
            mask[start] = false
            while let i = todo.popLast() {
                let (x, y) = (i % w, i / w)
                (x0, y0, x1, y1) = (min(x0, x), min(y0, y), max(x1, x), max(y1, y))
                for ny in max(0, y - 1)...min(h - 1, y + 1) {
                    for nx in max(0, x - 1)...min(w - 1, x + 1) where mask[ny * w + nx] {
                        mask[ny * w + nx] = false
                        todo.append(ny * w + nx)
                    }
                }
            }
            let (bw, bh) = (Double(x1 - x0), Double(y1 - y0))
            guard min(bw, bh) >= 3 else { continue }
            var total: Float = 0
            for y in y0...y1 { for x in x0...x1 { total += map[y * w + x] } }
            guard total / Float((x1 - x0 + 1) * (y1 - y0 + 1)) >= 0.5 else { continue }
            let grow = bw * bh * 1.6 / (2 * (bw + bh))
            let (sx, sy) = (Double(image.width) / Double(w), Double(image.height) / Double(h))
            let across = { (v: Double) in min(max((v * sx).rounded(.toNearestOrEven), 0), Double(image.width - 1)) }
            let down = { (v: Double) in min(max((v * sy).rounded(.toNearestOrEven), 0), Double(image.height - 1)) }
            let box = Box(across(Double(x0) - grow), down(Double(y0) - grow), across(Double(x1) + grow), down(Double(y1) + grow))
            if box.x1 - box.x0 > 3 && box.height > 3 { boxes.append(box) }
        }
        return boxes
    }

    private func recognize(_ image: Bitmap, _ area: (x: Int, y: Int, w: Int, h: Int)) throws -> (String, Double) {
        let ratio = Double(area.w) / Double(area.h)
        let width = Int(48 * max(320.0 / 48, ratio))
        let used = min(width, Int((48 * ratio).rounded(.up)))
        let out = try run(recognizer, image.planes(area, w: used, h: 48, stride: width), 48, width)
        let (steps, classes) = (Int(out.shape.1), Int(out.shape.2))
        var text = "", total = 0.0, count = 0, last = 0
        for t in 0..<steps {
            let row = out.data! + t * classes
            var best = 0
            for k in 1..<classes where row[k] > row[best] { best = k }
            if best != 0 && best != last {
                text += characters[best]
                total += Double(row[best])
                count += 1
            }
            last = best
        }
        return (text.trimmingCharacters(in: .whitespacesAndNewlines), count > 0 ? total / Double(count) : 0)
    }
}
