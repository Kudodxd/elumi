import AVFAudio
import Vision
import XCTest

/// Tự bấm Elumi (bản đã cài) trên iPad thật với video thật. Chạy từng bài bằng scheme ThuVideo.
final class ThuVideo: XCTestCase {
    private let elumi = XCUIApplication(bundleIdentifier: "io.github.kudodxd.elumi")
    private let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")

    override func setUp() { continueAfterFailure = false }

    func testTaiGoiDich() {
        moElumi()
        for ten in ["Anh", "Nhật", "Trung", "Hàn"] {
            let nut = elumi.buttons["Tải gói \(ten) → Việt"]
            guard nut.exists else { continue }
            nut.tap()
            let tai = elumi.buttons.matching(identifier: "arrow.down.circle")
            XCTAssert(tai.firstMatch.waitForExistence(timeout: 15))
            while tai.firstMatch.exists { tai.firstMatch.tap(); sleep(2) }
            chup("dang-tai-\(ten)")
            cay("dang-tai-\(ten)", elumi)
            let xong = nut.waitForNonExistence(timeout: 40)
            chup("sau-tai-\(ten)")
            cay("sau-tai-\(ten)", elumi)
            XCTAssert(xong, "gói \(ten) chưa tải xong")
        }
        chup("goi-xong")
    }

    func testDocPhuDe() {
        thu(cheDo: "Đọc phụ đề", dich: "Apple", video: "https://www.youtube.com/watch?v=YwAcvqFr5y0&t=300s", giay: 60)
    }

    /// Hơn 5 phút ở nền với model nặng nhất: xem hệ thống có tắt app vì dùng CPU nhiều không.
    func testDocPhuDeLau() {
        thu(cheDo: "Đọc phụ đề", dich: "Hy-MT3 1.8B", video: "https://www.youtube.com/watch?v=YwAcvqFr5y0&t=300s", giay: 330)
    }

    func testNgheTieng() { nghe("Tự nhận ra", dich: "Hy-MT3 1.8B") }
    func testNgheAnh() { nghe("Tiếng Anh", dich: "Hy-MT3 1.8B") }
    func testNgheApple() { nghe("Tự nhận ra", dich: "Apple") }

    private func nghe(_ tieng: String, dich: String) {
        thu(cheDo: "Nghe tiếng", dich: dich, tieng: tieng, video: "https://www.youtube.com/watch?v=yGHchGx0u5A&t=20s", giay: 90)
    }

    /// Bấm thử các nút còn lại sau khi đã đọc phụ đề được một lúc. Không sửa bảng tên và kiểu chữ của Minh.
    func testCacNut() {
        continueAfterFailure = true
        batDauXem(cheDo: "Đọc phụ đề", dich: "Hy-MT3 1.8B", video: "https://www.youtube.com/watch?v=YwAcvqFr5y0&t=300s")
        sleep(30)
        elumi.activate()
        XCTAssert(elumi.buttons["Tạm dừng"].waitForExistence(timeout: 10))
        elumi.buttons["Tạm dừng"].tap()
        XCTAssert(elumi.buttons["Tiếp tục"].waitForExistence(timeout: 5))
        chup("tam-dung")
        elumi.buttons["Tiếp tục"].tap()

        elumi.buttons["Câu đã qua"].tap()
        XCTAssert(elumi.navigationBars["Các câu đã qua"].waitForExistence(timeout: 5))
        chup("cau-da-qua")
        cay("cau-da-qua", elumi)
        let tu = elumi.links.allElementsBoundByIndex.last { $0.isHittable }
        XCTAssertNotNil(tu, "không thấy từ nào bấm được")
        tu?.tap()
        sleep(8)
        chup("nghia-cua-tu")
        cay("nghia-cua-tu", elumi)
        dong()
        dong()

        dichVung()
        elumi.buttons["Dừng"].tap()
        sleep(1)
        chup("da-dung")
    }

    /// Các tấm không cần ghi màn hình. Chạy được cả trên máy giả lập; ở đó thì thử luôn Dịch một vùng, với ảnh mẫu do
    /// bản dựng cho máy giả lập đưa vào.
    func testCacTam() {
        continueAfterFailure = true
        moElumi(dich: "Hy-MT3 1.8B")
        elumi.buttons["Kiểu chữ"].tap()
        sleep(1)
        chup("kieu-chu")
        dong()
        for ten in ["Bảng tên", "Số đo"] {
            elumi.buttons["Thêm"].tap()
            elumi.buttons[ten].tap()
            sleep(1)
            chup(ten)
            dong()
        }
        elumi.buttons["Câu đã qua"].tap()
        sleep(1)
        chup("cau-da-qua")
        dong()
        #if targetEnvironment(simulator)
        dichVung()
        #endif
        XCTAssert(elumi.buttons["Thêm"].isHittable, "còn tấm chưa đóng")
    }

    private func dichVung() {
        elumi.buttons["Thêm"].tap()
        elumi.buttons["Dịch một vùng màn hình"].tap()
        XCTAssert(elumi.buttons["Dịch"].waitForExistence(timeout: 5))
        let cho = elumi.windows.firstMatch
        cho.coordinate(withNormalizedOffset: CGVector(dx: 0.35, dy: 0.40))
            .press(forDuration: 0.2, thenDragTo: cho.coordinate(withNormalizedOffset: CGVector(dx: 0.65, dy: 0.60)))
        chup("chon-vung-dich")
        elumi.buttons["Dịch"].tap()
        let xong = elumi.staticTexts["Bản dịch"].waitForExistence(timeout: 40)
        chup("dich-vung")
        XCTAssert(xong, "chưa dịch được vùng nào")
        dong()
    }

    /// Xoay iPad khi Elumi hiện rồi khi Elumi ở nền, để xem khung hình ghi được có đúng hướng không.
    func testHuong() {
        let cu = XCUIDevice.shared.orientation
        giu(XCTAttachment(string: "\(cu.rawValue)"), "huong-cu")
        moElumi()
        elumi.buttons["Đọc phụ đề"].tap()
        elumi.buttons["Bắt đầu"].tap()
        let chiaSe = springboard.buttons["Share Entire Screen"]
        XCTAssert(chiaSe.waitForExistence(timeout: 10))
        chiaSe.tap()
        sleep(3)
        for noi in ["elumi", "brave"] {
            if noi == "brave" { moBrave() } else { elumi.activate() }
            for (ten, huong) in [("doc", UIDeviceOrientation.portrait), ("ngang-trai", .landscapeLeft), ("ngang-phai", .landscapeRight)] {
                XCUIDevice.shared.orientation = huong
                sleep(6)
                chup("\(noi)-\(ten)")
            }
        }
        if cu.isValidInterfaceOrientation { XCUIDevice.shared.orientation = cu }
        elumi.activate()
        elumi.buttons["Dừng"].tap()
    }

    // MARK: Các bước

    /// Đóng tấm trên cùng.
    private func dong() {
        let nut = elumi.buttons.matching(identifier: "Xong").allElementsBoundByIndex.last { $0.isHittable }
        XCTAssertNotNil(nut, "không thấy nút Xong")
        nut?.tap()
        sleep(1)
    }

    /// Mở lại từ đầu, nên nhật ký của mỗi bài là một file mới.
    private func moElumi(dich: String = "Apple") {
        elumi.terminate()
        elumi.activate()
        XCTAssert(elumi.buttons[dich].waitForExistence(timeout: 10))
        elumi.buttons[dich].tap()
        sleep(1)
        chup("mo")
    }

    /// Tới lúc video đang chạy trong Brave, Elumi ở nền.
    private func batDauXem(cheDo: String, dich: String, tieng: String = "", video: String) {
        XCTAssertEqual(AVAudioSession.sharedInstance().outputVolume, 0, "loa còn tiếng, không mở video")
        addTeardownBlock { @MainActor [self] in
            elumi.activate()
            if elumi.buttons["Dừng"].exists { elumi.buttons["Dừng"].tap() }
        }
        moElumi(dich: dich)
        elumi.buttons[cheDo].tap()
        if !tieng.isEmpty { elumi.buttons[tieng].tap() }
        elumi.buttons["Cửa sổ nổi"].tap()
        sleep(2)
        elumi.buttons["Bắt đầu"].tap()
        let chiaSe = springboard.buttons["Share Entire Screen"]
        XCTAssert(chiaSe.waitForExistence(timeout: 10))
        chup("bang-chia-se")
        chiaSe.tap()
        sleep(5)
        chup("da-chia-se")
        moBrave(video)
        sleep(8)
        if cheDo == "Nghe tiếng" { cham(95, 198) }  // YouTube trong Brave tự chạy nhưng tắt tiếng
        chup("video-0s")
    }

    private func thu(cheDo: String, dich: String, tieng: String = "", video: String, giay: Int) {
        batDauXem(cheDo: cheDo, dich: dich, tieng: tieng, video: video)
        batDau = Date()
        for i in 1...giay / 10 {
            Thread.sleep(until: batDau.addingTimeInterval(Double(i) * 10))
            chup("video-\(i * 10)s")
        }
        Thread.sleep(until: batDau.addingTimeInterval(Double(giay)))
        cay("cuoi-he-thong", springboard)
        elumi.activate()  // Brave xuống nền thì video tự dừng
        XCTAssert(elumi.buttons["Dừng"].waitForExistence(timeout: 10))
        sleep(2)
        chup("ve-elumi")
        if cheDo == "Đọc phụ đề" {  // ảnh ở đây là đúng thứ phần đọc chữ nhận được
            elumi.buttons["Chọn vùng"].tap()
            sleep(2)
            chup("chon-vung")
            elumi.buttons["Xong"].tap()
            sleep(1)
        }
        elumi.buttons["Dừng"].tap()
        sleep(1)
        chup("da-dung")
    }

    private var batDau = Date()

    /// Trang YouTube làm công cụ thử không hỏi được trình duyệt ("has not loaded accessibility"), nên nhờ máy Mac mở
    /// (chay.sh đọc dòng này trong nhật ký), còn ở đây chỉ nhìn ảnh chụp và chạm theo điểm.
    private func moBrave(_ trang: String = "") {
        XCTContext.runActivity(named: "MAC mở Brave \(trang)") { _ in
            for _ in 0..<15 where !braveTruocMat() { sleep(1) }
        }
        XCTAssert(braveTruocMat(), "Brave không mở")
    }

    /// Thanh trạng thái của iPadOS ghi tên app đang ở trước mặt.
    private func braveTruocMat() -> Bool {
        let anh = XCUIScreen.main.screenshot().image
        let goc = UIGraphicsImageRenderer(size: CGSize(width: 420, height: 32)).image { _ in anh.draw(at: .zero) }
        let doc = VNRecognizeTextRequest()
        try? VNImageRequestHandler(cgImage: goc.cgImage!).perform([doc])
        return (doc.results ?? []).contains { $0.topCandidates(1).first?.string.contains("Brave") == true }
    }

    /// Chạm theo điểm trên màn hình nằm ngang 1180×820. Brave không ở trước mặt thì không chạm gì cả.
    private func cham(_ x: Double, _ y: Double) {
        XCTAssert(braveTruocMat(), "Brave không ở trước mặt")
        springboard.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: x, dy: y)).tap()
    }

    /// Đang là đêm: chạy bài này trước để tắt tiếng loa. iPad nằm ngang thì hai nút âm lượng đổi chỗ, volumeUp là giảm.
    func testLoa1TatTieng() {
        elumi.activate()
        for _ in 0..<18 { XCUIDevice.shared.press(.volumeUp) }
        chup("loa")
        cay("loa", springboard)
    }

    /// outputVolume chỉ đúng ở lần đọc đầu của mỗi lần chạy.
    func testLoa2DaTat() {
        XCTAssertEqual(AVAudioSession.sharedInstance().outputVolume, 0, "loa còn tiếng, không mở video")
    }

    /// Chạy sau cùng: chọn lại bộ dịch Apple, trả loa về 15/16 (khoảng 95%), rồi dừng Elumi. iPad phải nằm ngang.
    func testTraLai() {
        moElumi()
        for _ in 0..<15 { XCUIDevice.shared.press(.volumeDown) }
        giu(XCTAttachment(string: "\(AVAudioSession.sharedInstance().outputVolume)"), "am-luong")
        chup("tra-lai")
        elumi.terminate()
    }

    // MARK: Ảnh và cây giao diện, giữ trong .xcresult

    private func chup(_ ten: String) { giu(XCTAttachment(screenshot: XCUIScreen.main.screenshot()), ten) }
    private func cay(_ ten: String, _ app: XCUIApplication) { giu(XCTAttachment(string: app.debugDescription), "cay-" + ten) }
    private func giu(_ vat: XCTAttachment, _ ten: String) {
        vat.name = ten
        vat.lifetime = .keepAlways
        add(vat)
    }
}
