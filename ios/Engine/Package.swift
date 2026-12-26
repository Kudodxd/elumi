// swift-tools-version: 6.0
// Đọc chữ (ONNX Runtime) và model dịch chạy trên máy (llama.cpp). Chạy lay-thu-vien.sh một lần trước khi dựng.
import PackageDescription

let package = Package(
    name: "Engine",
    platforms: [.iOS("27.0")],
    products: [.library(name: "Engine", targets: ["Engine"])],
    dependencies: [.package(path: "../Core")],
    targets: [
        .binaryTarget(name: "onnxruntime", path: "Frameworks/onnxruntime.xcframework"),
        .binaryTarget(name: "llama", path: "Frameworks/llama.xcframework"),
        .target(name: "CNet", dependencies: ["onnxruntime"], linkerSettings: [.linkedLibrary("c++")]),
        .target(name: "Engine", dependencies: ["CNet", "llama", "Core"], swiftSettings: [.swiftLanguageMode(.v5)]),
    ])
