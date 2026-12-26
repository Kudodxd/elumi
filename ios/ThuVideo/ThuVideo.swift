import XCTest

/// Thao tác thay người dùng trên iPad thật: tải gói dịch, rồi cho Elumi chạy trong lúc một video đang phát.
/// Chỉ chạy tay từ máy Mac đang cắm iPad. Số đo nằm trong nhật ký của app, ảnh chụp nằm trong kết quả của Xcode.
@MainActor
final class ThuVideo: XCTestCase {
    private let elumi = XCUIApplication(bundleIdentifier: "io.github.kudodxd.elumi")
    private let system = XCUIApplication(bundleIdentifier: "com.apple.springboard")

    override func setUp() async throws { continueAfterFailure = false }

    func testTaiGoiDich() {
        elumi.activate()
        elumi.buttons["Apple"].tap()
        for name in ["Anh", "Nhật", "Trung", "Hàn"] {
            let button = elumi.buttons["Tải gói \(name) → Việt"]
            guard button.waitForExistence(timeout: 3) else { continue }
            button.tap()
            tap(["Download", "Tải về", "Tải xuống", "ダウンロード"], in: [elumi, system])
            let gone = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: button)
            XCTAssertEqual(XCTWaiter.wait(for: [gone], timeout: 180), .completed, "gói \(name) chưa tải xong")
        }
        picture("gói dịch")
    }

    func testDocPhuDe() { run(mode: "Đọc phụ đề", language: nil, video: "https://www.youtube.com/watch?v=YwAcvqFr5y0&t=300s", seconds: 75) }

    func testNgheTieng() { run(mode: "Nghe tiếng", language: "Tiếng Anh", video: "https://www.youtube.com/watch?v=yGHchGx0u5A&t=20s", seconds: 90) }

    private func run(mode: String, language: String?, video: String, seconds: Int) {
        for _ in 0..<16 { XCUIDevice.shared.press(.volumeDown) }  // đang đêm: tắt loa trước
        elumi.activate()
        if elumi.buttons["Dừng"].exists { elumi.buttons["Dừng"].tap() }
        elumi.buttons[mode].tap()
        if let language { elumi.buttons[language].tap() }
        elumi.buttons["Apple"].tap()
        elumi.buttons["Cửa sổ nổi"].tap()
        elumi.buttons["Bắt đầu"].tap()
        sleep(2)
        picture("bảng chia sẻ màn hình")
        print(system.debugDescription)
        tap(["Start Recording", "Share Screen", "Start", "Allow", "Bắt đầu ghi", "Chia sẻ màn hình", "Cho phép"], in: [system, elumi])
        XCTAssert(elumi.staticTexts["Đang ghi màn hình"].waitForExistence(timeout: 10) || elumi.staticTexts["đang nghe"].exists)
        XCUIDevice.shared.system.open(URL(string: video)!)
        for i in 0..<(seconds / 10) {
            sleep(10)
            picture("\(mode) giây \((i + 1) * 10)")
        }
        elumi.activate()
        picture("\(mode) xong")
        elumi.buttons["Dừng"].tap()
    }

    /// Bấm nút đầu tiên tìm thấy trong các tên có thể có (iPad có thể đang dùng tiếng Anh, Việt hay Nhật).
    private func tap(_ names: [String], in apps: [XCUIApplication]) {
        let end = Date.now + 10
        while Date.now < end {
            for app in apps {
                for name in names where app.buttons[name].firstMatch.exists { return app.buttons[name].firstMatch.tap() }
            }
            usleep(300_000)
        }
        picture("không thấy nút")
        XCTFail("không thấy nút nào trong \(names)")
    }

    private func picture(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }
}
