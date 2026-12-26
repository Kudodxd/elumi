import AVKit
import Engine
import SwiftUI

/// Màu nền của mọi thứ Elumi vẽ ra, để phần đọc chữ biết mà bỏ qua chữ của chính mình.
let ownColor = UIColor(red: CGFloat(Ocr.ownBackground.red) / 255, green: CGFloat(Ocr.ownBackground.green) / 255,
                       blue: CGFloat(Ocr.ownBackground.blue) / 255, alpha: 1)

/// Cửa sổ nổi hiện phụ đề trên các app khác. Hệ thống chỉ cho nổi video, nên phụ đề được vẽ thành từng khung hình.
@MainActor
final class Pip: NSObject, AVPictureInPictureControllerDelegate, @preconcurrency AVPictureInPictureSampleBufferPlaybackDelegate {
    static let size = CGSize(width: 1280, height: 256)
    let layer = AVSampleBufferDisplayLayer()
    var onPause: (Bool) -> Void = { _ in }  // nút tạm dừng trên cửa sổ nổi
    private var paused = false
    private var controller: AVPictureInPictureController?
    private let note: (String) -> Void

    init(note: @escaping (String) -> Void) {
        self.note = note
        super.init()
        show(top: "", main: "Phụ đề dịch sẽ hiện ở đây")
    }

    func prepare() {
        guard controller == nil else { return }
        guard AVPictureInPictureController.isPictureInPictureSupported() else { return note("máy không có cửa sổ nổi") }
        do {
            try AVAudioSession.sharedInstance().setCategory(.playback, options: .mixWithOthers)
            try AVAudioSession.sharedInstance().setActive(true)
        } catch { note("LỖI âm thanh: \(error.localizedDescription)") }
        let new = AVPictureInPictureController(contentSource: .init(sampleBufferDisplayLayer: layer, playbackDelegate: self))
        new.delegate = self
        new.requiresLinearPlayback = true
        new.canStartPictureInPictureAutomaticallyFromInline = true
        controller = new
    }

    func toggle() {
        guard let controller else { return }
        if controller.isPictureInPictureActive { controller.stopPictureInPicture() } else { controller.startPictureInPicture() }
    }

    /// top: chữ gốc, màu vàng, một dòng. main: bản dịch, màu trắng, tối đa hai dòng.
    func show(top: String, main: String) {
        guard let sample = Self.sample(draw: { Self.draw(top, main) }) else { return }
        if layer.sampleBufferRenderer.status == .failed { layer.sampleBufferRenderer.flush() }
        layer.sampleBufferRenderer.enqueue(sample)
    }

    private static func draw(_ top: String, _ main: String) {
        let style = NSMutableParagraphStyle()
        style.alignment = .center
        style.lineBreakMode = .byTruncatingHead
        var area = CGRect(origin: .zero, size: size).insetBy(dx: 24, dy: 10)
        if !top.isEmpty {
            NSAttributedString(string: top, attributes: [.font: UIFont.systemFont(ofSize: 38, weight: .medium), .foregroundColor: UIColor.systemYellow, .paragraphStyle: style])
                .draw(with: CGRect(x: area.minX, y: area.minY, width: area.width, height: 48), options: [.usesLineFragmentOrigin, .truncatesLastVisibleLine], context: nil)
            area = CGRect(x: area.minX, y: area.minY + 54, width: area.width, height: area.height - 54)
        }
        let wrapped = NSMutableParagraphStyle()
        wrapped.alignment = .center
        var font: CGFloat = 76, text = NSAttributedString(), needed = CGRect.zero
        repeat {
            text = NSAttributedString(string: main, attributes: [.font: UIFont.systemFont(ofSize: font, weight: .semibold), .foregroundColor: UIColor.white, .paragraphStyle: wrapped])
            needed = text.boundingRect(with: CGSize(width: area.width, height: .infinity), options: .usesLineFragmentOrigin, context: nil)
            font -= 6
        } while needed.height > area.height && font > 30
        text.draw(with: CGRect(x: area.minX, y: area.minY + max(0, (area.height - needed.height) / 2), width: area.width, height: area.height), options: .usesLineFragmentOrigin, context: nil)
    }

    private static func sample(draw: () -> Void) -> CMSampleBuffer? {
        var made: CVPixelBuffer?
        let options = [kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary] as CFDictionary
        CVPixelBufferCreate(nil, Int(size.width), Int(size.height), kCVPixelFormatType_32BGRA, options, &made)
        guard let buffer = made else { return nil }
        CVPixelBufferLockBaseAddress(buffer, [])
        if let context = CGContext(data: CVPixelBufferGetBaseAddress(buffer), width: Int(size.width), height: Int(size.height), bitsPerComponent: 8,
                                   bytesPerRow: CVPixelBufferGetBytesPerRow(buffer), space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                   bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue) {
            context.translateBy(x: 0, y: size.height)
            context.scaleBy(x: 1, y: -1)
            UIGraphicsPushContext(context)
            ownColor.setFill()
            context.fill(CGRect(origin: .zero, size: size))
            draw()
            UIGraphicsPopContext()
        }
        CVPixelBufferUnlockBaseAddress(buffer, [])
        guard let format = try? CMVideoFormatDescription(imageBuffer: buffer) else { return nil }
        let now = CMSampleTimingInfo(duration: .invalid, presentationTimeStamp: CMClockGetTime(CMClockGetHostTimeClock()), decodeTimeStamp: .invalid)
        guard let sample = try? CMSampleBuffer(imageBuffer: buffer, formatDescription: format, sampleTiming: now) else { return nil }
        sample.sampleAttachments[0][.displayImmediately] = true
        return sample
    }

    func pictureInPictureControllerDidStartPictureInPicture(_ controller: AVPictureInPictureController) { note("cửa sổ nổi: mở") }
    func pictureInPictureControllerDidStopPictureInPicture(_ controller: AVPictureInPictureController) { note("cửa sổ nổi: đóng") }
    func pictureInPictureController(_ controller: AVPictureInPictureController, failedToStartPictureInPictureWithError error: any Error) {
        note("LỖI cửa sổ nổi: \(error.localizedDescription)")
    }

    func paused(_ on: Bool) {
        paused = on
        controller?.invalidatePlaybackState()
    }

    // Phụ đề chạy trực tiếp, không tua.
    func pictureInPictureController(_ controller: AVPictureInPictureController, setPlaying playing: Bool) { onPause(!playing) }
    func pictureInPictureControllerTimeRangeForPlayback(_ controller: AVPictureInPictureController) -> CMTimeRange {
        CMTimeRange(start: .negativeInfinity, duration: .positiveInfinity)
    }
    func pictureInPictureControllerIsPlaybackPaused(_ controller: AVPictureInPictureController) -> Bool { paused }
    func pictureInPictureController(_ controller: AVPictureInPictureController, didTransitionToRenderSize size: CMVideoDimensions) {}
    func pictureInPictureController(_ controller: AVPictureInPictureController, skipByInterval interval: CMTime, completion: @escaping () -> Void) { completion() }
}

/// Khung xem trước. Cửa sổ nổi chỉ mở được khi hình của nó đang hiện trong app.
struct PipPreview: UIViewRepresentable {
    let pip: Pip

    final class Holder: UIView {
        var content: CALayer?
        override func layoutSubviews() {
            super.layoutSubviews()
            content?.frame = bounds
        }
    }

    func makeUIView(context: Context) -> Holder {
        let view = Holder()
        view.content = pip.layer
        view.layer.addSublayer(pip.layer)
        pip.prepare()
        return view
    }

    func updateUIView(_ view: Holder, context: Context) {}
}
