// swift-tools-version: 6.0
// Phần xử lý chữ, không phụ thuộc thư viện nào: chạy thử được bằng `swift test` trên Linux và macOS.
import PackageDescription

let package = Package(
    name: "Core",
    platforms: [.iOS("27.0"), .macOS("15.0")],
    products: [.library(name: "Core", targets: ["Core"])],
    targets: [
        .target(name: "Core", swiftSettings: [.swiftLanguageMode(.v5)]),
        .testTarget(name: "CoreTests", dependencies: ["Core"], resources: [.copy("mau")],
                    swiftSettings: [.swiftLanguageMode(.v5)]),
    ])
