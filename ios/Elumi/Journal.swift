import Foundation
import UIKit
import os

/// Nhật ký đo: hiện trong app và ghi ra Documents/nhat-ky.txt để chép về máy Mac.
@MainActor @Observable
final class Journal {
    private(set) var lines: [String] = []
    let file = URL.documentsDirectory.appending(path: "nhat-ky.txt")
    @ObservationIgnored private let started = ContinuousClock.now

    init() {
        try? Data().write(to: file)
        let device = UIDevice.current
        add("\(device.model) \(device.systemName) \(device.systemVersion), \(ProcessInfo.processInfo.physicalMemory / 1_048_576) MB RAM")
    }

    func add(_ text: String) {
        let place = UIApplication.shared.applicationState == .background ? "nền" : "hiện"
        let time = (ContinuousClock.now - started) / .seconds(1)
        let line = String(format: "%7.2f\t%@\t%4d MB\tnóng %d\t%@", time, place, os_proc_available_memory() / 1_048_576,
                          ProcessInfo.processInfo.thermalState.rawValue, text)
        lines = (lines + [line]).suffix(200)
        if let handle = try? FileHandle(forWritingTo: file) {
            handle.seekToEndOfFile()
            handle.write(Data((line + "\n").utf8))
            try? handle.close()
        }
    }
}
