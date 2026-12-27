import CoreMedia
import ScreenCaptureKit

/// Ghi cả màn hình (và tiếng) sau khi người dùng đồng ý trên bảng chọn của hệ thống.
/// Chạy tiếp được khi app ở nền nhờ chế độ nền `screen-capture` trong Info.plist.
final class ScreenCapture: NSObject, SCContentSharingPickerObserver, SCStreamOutput, SCStreamDelegate {
    private let sound: Bool
    private let onFrame: (CVPixelBuffer, CGImagePropertyOrientation?) -> Void
    private let onSound: (CMSampleBuffer) -> Void
    private let onChange: (_ running: Bool, _ note: String) -> Void
    private var stream: SCStream?
    private let queue = DispatchQueue(label: "elumi.capture", qos: .userInitiated)

    init(sound: Bool, onFrame: @escaping (CVPixelBuffer, CGImagePropertyOrientation?) -> Void,
         onSound: @escaping (CMSampleBuffer) -> Void, onChange: @escaping (Bool, String) -> Void) {
        (self.sound, self.onFrame, self.onSound, self.onChange) = (sound, onFrame, onSound, onChange)
    }

    @MainActor func start() {
        let picker = SCContentSharingPicker.shared
        guard picker.isAvailable else { return onChange(false, "Máy này không cho ghi màn hình.") }
        picker.add(self)
        picker.isActive = true
        picker.present(using: .display)
    }

    @MainActor func stop() {
        SCContentSharingPicker.shared.remove(self)
        SCContentSharingPicker.shared.isActive = false
        stream?.stopCapture { _ in }
        stream = nil
    }

    func contentSharingPicker(_ picker: SCContentSharingPicker, didUpdateWith filter: SCContentFilter, for stream: SCStream?) {
        let settings = SCStreamConfiguration()
        settings.capturesAudio = sound
        settings.excludesCurrentProcessAudio = true
        if sound { (settings.width, settings.height) = (240, 160) }  // nghe tiếng thì không cần xem hình
        let new = SCStream(filter: filter, configuration: settings, delegate: self)
        do {
            try new.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
            if sound { try new.addStreamOutput(self, type: .audio, sampleHandlerQueue: queue) }
        } catch {
            return onChange(false, "Không ghi được màn hình: \(error.localizedDescription)")
        }
        self.stream?.stopCapture { _ in }
        self.stream = new
        new.startCapture { [onChange] error in
            onChange(error == nil, error.map { "Không ghi được màn hình: \($0.localizedDescription)" } ?? "Đang ghi màn hình")
        }
    }

    func contentSharingPicker(_ picker: SCContentSharingPicker, didCancelFor stream: SCStream?) {
        onChange(false, "Chưa chọn màn hình.")
    }

    func contentSharingPickerStartDidFailWithError(_ error: any Error) {
        onChange(false, "Không mở được bảng chọn: \(error.localizedDescription)")
    }

    func stream(_ stream: SCStream, didStopWithError error: any Error) {
        onChange(false, "Đã ngừng ghi: \(error.localizedDescription) (\((error as NSError).code))")
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer, of type: SCStreamOutputType) {
        if type == .audio { return onSound(sample) }
        guard type == .screen, let image = sample.imageBuffer,
              let info = (CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]])?.first,
              info[.status] as? Int == SCFrameStatus.complete.rawValue else { return }
        // iPadOS 27.2 không gửi hướng này: lúc đó Reader tự tìm.
        let turned = (info[.videoOrientation] as? NSNumber).flatMap { CGImagePropertyOrientation(rawValue: $0.uint32Value) }
        onFrame(image, turned)
    }
}
