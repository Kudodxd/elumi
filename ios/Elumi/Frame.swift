import CoreGraphics
import CoreVideo
import Engine
import ImageIO

/// Khung hình gần nhất của màn hình. Đổi sang BGR bằng CPU, vì app chạy nền không được dùng card đồ hoạ.
struct Frame {
    let buffer: CVPixelBuffer
    var turned: CGImagePropertyOrientation?  // nil: hệ thống không cho biết

    /// Bốn hướng, mỗi hướng sau là xoay thêm 90° theo chiều kim đồng hồ.
    static let turns: [CGImagePropertyOrientation] = [.up, .right, .down, .left]

    private var sideways: Bool { turned == .left || turned == .right }
    var width: Int { sideways ? CVPixelBufferGetHeight(buffer) : CVPixelBufferGetWidth(buffer) }
    var height: Int { sideways ? CVPixelBufferGetWidth(buffer) : CVPixelBufferGetHeight(buffer) }

    var format: String {
        let code = CVPixelBufferGetPixelFormatType(buffer)
        return String(decoding: [24, 16, 8, 0].map { UInt8(truncatingIfNeeded: code >> $0) }, as: UTF8.self)
    }

    /// Phần `area` (tỉ lệ 0…1 của màn hình lúc nhìn thẳng), cứ `step` điểm lấy một. nil nếu gặp định dạng lạ.
    func bitmap(_ area: CGRect, step: Int = 1) -> Bitmap? {
        let (left, top) = (Int(area.minX * CGFloat(width)), Int(area.minY * CGFloat(height)))
        let w = min(width - left, Int(area.width * CGFloat(width))) / step
        let h = min(height - top, Int(area.height * CGFloat(height))) / step
        guard w > 0, h > 0 else { return nil }
        CVPixelBufferLockBaseAddress(buffer, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }

        // Điểm (u, v) nhìn thẳng nằm ở cột x, hàng y nào trong bộ nhớ.
        let (bw, bh) = (CVPixelBufferGetWidth(buffer), CVPixelBufferGetHeight(buffer))
        let place: (Int, Int) -> (Int, Int) = switch turned {
        case .right: { u, v in (v, bh - 1 - u) }
        case .left: { u, v in (bw - 1 - v, u) }
        case .down: { u, v in (bw - 1 - u, bh - 1 - v) }
        default: { u, v in (u, v) }
        }
        let start = place(left, top), across = place(left + step, top), down = place(left, top + step)
        let (ux, uy) = (across.0 - start.0, across.1 - start.1), (vx, vy) = (down.0 - start.0, down.1 - start.1)

        var out = [UInt8](repeating: 0, count: w * h * 3)
        let code = CVPixelBufferGetPixelFormatType(buffer)
        if code == kCVPixelFormatType_32BGRA, let base = CVPixelBufferGetBaseAddress(buffer)?.assumingMemoryBound(to: UInt8.self) {
            let row = CVPixelBufferGetBytesPerRow(buffer)
            out.withUnsafeMutableBufferPointer { out in
                for v in 0..<h {
                    var (x, y) = (start.0 + vx * v, start.1 + vy * v)
                    for u in 0..<w {
                        let from = base + y * row + x * 4, to = (v * w + u) * 3
                        (out[to], out[to + 1], out[to + 2]) = (from[0], from[1], from[2])
                        x += ux
                        y += uy
                    }
                }
            }
        } else if [kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange, kCVPixelFormatType_420YpCbCr8BiPlanarFullRange].contains(code),
                  let light = CVPixelBufferGetBaseAddressOfPlane(buffer, 0)?.assumingMemoryBound(to: UInt8.self),
                  let colour = CVPixelBufferGetBaseAddressOfPlane(buffer, 1)?.assumingMemoryBound(to: UInt8.self) {
            let (row, colourRow) = (CVPixelBufferGetBytesPerRowOfPlane(buffer, 0), CVPixelBufferGetBytesPerRowOfPlane(buffer, 1))
            let full = code == kCVPixelFormatType_420YpCbCr8BiPlanarFullRange
            // Hệ số BT.709 nhân 1024.
            let (zero, gain, chroma) = full ? (0, 1024, 1024) : (16, 1192, 1166)
            let (rv, gu, gv, bu) = (1613 * chroma / 1024, 192 * chroma / 1024, 479 * chroma / 1024, 1900 * chroma / 1024)
            out.withUnsafeMutableBufferPointer { out in
                for v in 0..<h {
                    var (x, y) = (start.0 + vx * v, start.1 + vy * v)
                    for u in 0..<w {
                        let l = (Int(light[y * row + x]) - zero) * gain + 512
                        let pair = colour + (y >> 1) * colourRow + (x & ~1)
                        let (cb, cr) = (Int(pair[0]) - 128, Int(pair[1]) - 128)
                        let to = (v * w + u) * 3
                        out[to] = UInt8(clamping: (l + bu * cb) >> 10)
                        out[to + 1] = UInt8(clamping: (l - gu * cb - gv * cr) >> 10)
                        out[to + 2] = UInt8(clamping: (l + rv * cr) >> 10)
                        x += ux
                        y += uy
                    }
                }
            }
        } else {
            return nil
        }
        return Bitmap(width: w, height: h, data: out)
    }
}

extension Bitmap {
    /// Lưới 160×40 điểm sáng tối, để biết hình có đổi không.
    var signature: [Int] {
        (0..<40).flatMap { v in
            (0..<160).map { u in
                let at = (v * height / 40 * width + u * width / 160) * 3
                return (Int(data[at]) + 2 * Int(data[at + 1]) + Int(data[at + 2])) / 4
            }
        }
    }

    /// Phần `area` của ảnh, tính theo tỉ lệ 0…1.
    func crop(_ area: CGRect) -> Bitmap {
        let (x, y) = (Int(area.minX * CGFloat(width)), Int(area.minY * CGFloat(height)))
        let w = min(width - x, Int(area.width * CGFloat(width))), h = min(height - y, Int(area.height * CGFloat(height)))
        return Bitmap(width: w, height: h, data: (y..<y + h).flatMap { data[($0 * width + x) * 3..<($0 * width + x + w) * 3] })
    }

    var picture: CGImage? {
        var pixels = [UInt8](repeating: 255, count: width * height * 4)
        for i in 0..<(width * height) { for c in 0..<3 { pixels[i * 4 + c] = data[i * 3 + 2 - c] } }
        guard let provider = CGDataProvider(data: Data(pixels) as CFData) else { return nil }
        return CGImage(width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: width * 4,
                       space: CGColorSpace(name: CGColorSpace.sRGB)!,
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue), provider: provider,
                       decode: nil, shouldInterpolate: true, intent: .defaultIntent)
    }
}
