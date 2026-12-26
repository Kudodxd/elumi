// Nghe tiếng đang phát trên máy bằng ScreenCaptureKit và ghi ra stdout.
//
// stdout: mẫu Float32 liên tục, 16 kHz, một kênh, không có phần đầu.
// stderr: từng dòng JSON, {"ready":true} khi bắt đầu nghe hoặc {"error":"…"}.
// Dùng chung quyền Ghi màn hình của Màn Dịch, không dùng micro. Không ghi gì ra
// file. stdin đóng (app đã thoát) thì chương trình tự thoát.
import CoreMedia
import Foundation
import ScreenCaptureKit

func say(_ message: [String: Any]) {
    let data = try! JSONSerialization.data(withJSONObject: message)
    FileHandle.standardError.write(data + Data("\n".utf8))
}

func fail(_ error: Error) -> Never {
    let e = error as NSError
    say(["error": e.localizedDescription, "domain": e.domain, "code": e.code])
    exit(1)
}

final class Listener: NSObject, SCStreamOutput, SCStreamDelegate {
    var checked = false

    func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .audio, buffer.isValid, buffer.numSamples > 0 else { return }
        if !checked, let format = buffer.formatDescription?.audioStreamBasicDescription {
            checked = true
            if format.mSampleRate != 16000 || format.mBitsPerChannel != 32 {
                say(["error": "định dạng tiếng lạ: \(format.mSampleRate) Hz, \(format.mBitsPerChannel) bit"])
                exit(1)
            }
        }
        try? buffer.withAudioBufferList { list, _ in
            // Một kênh nên chỉ có một vùng nhớ; máy vẫn trả hai kênh thì lấy kênh đầu.
            guard let first = list.first, let bytes = first.mData else { return }
            var sent = 0
            let size = Int(first.mDataByteSize)
            while sent < size {
                let n = write(1, bytes + sent, size - sent)
                if n <= 0 { exit(0) }  // app không còn nghe nữa
                sent += n
            }
        }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) { fail(error) }
}

@main
struct SystemAudio {
    static let listener = Listener()
    static var stream: SCStream?

    static func main() async {
        signal(SIGPIPE, SIG_IGN)
        Thread.detachNewThread {
            while readLine() != nil {}
            exit(0)
        }
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
            guard let display = content.displays.first else { throw CocoaError(.featureUnsupported) }
            let config = SCStreamConfiguration()
            config.capturesAudio = true
            config.excludesCurrentProcessAudio = true
            config.sampleRate = 16000
            config.channelCount = 1
            // Chỉ cần tiếng: để phần hình nhỏ và thưa nhất, nhận rồi bỏ.
            config.width = 2
            config.height = 2
            config.minimumFrameInterval = CMTime(value: 5, timescale: 1)
            config.showsCursor = false
            let filter = SCContentFilter(display: display, excludingWindows: [])
            let stream = SCStream(filter: filter, configuration: config, delegate: listener)
            let queue = DispatchQueue(label: "am-thanh")
            try stream.addStreamOutput(listener, type: .audio, sampleHandlerQueue: queue)
            try stream.addStreamOutput(listener, type: .screen, sampleHandlerQueue: queue)
            try await stream.startCapture()
            self.stream = stream
            say(["ready": true])
        } catch {
            fail(error)
        }
        while true { try? await Task.sleep(nanoseconds: 3_600_000_000_000) }
    }
}
