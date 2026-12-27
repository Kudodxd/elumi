// So với kết quả của bản Mac trên cùng dữ liệu (mau/chu.json, tạo bằng tao-mau.py).
import Foundation
import Testing

@testable import Core

private let samples: [String: [Any]] = {
    let url = Bundle.module.url(forResource: "mau/chu", withExtension: "json")!
    return try! JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: [Any]]
}()

private func boxes(_ value: Any) -> [Box] {
    (value as! [[NSNumber]]).map { Box($0[0].doubleValue, $0[1].doubleValue, $0[2].doubleValue, $0[3].doubleValue) }
}

@Test func normalizing() {
    for pair in samples["normalize"] as! [[String]] { #expect(normalize(pair[0]) == pair[1]) }
}

@Test func strayLines() {
    for text in ["13:25", "20 120/80 (93) 36.5 c", "X", "1", "一", "…"] { #expect(isStray(text), "\(text)") }
    for text in ["好", "走！", "OK", "13年", "No", "你 1"] { #expect(!isStray(text), "\(text)") }
}

@Test func joining() {
    for case let pair as [Any] in samples["join"]! { #expect(joinText(pair[0] as! [String]) == pair[1] as! String) }
}

@Test func comparing() {
    for t in samples["compare"] as! [[String]] { #expect(compare(t[0], t[1]).rawValue == t[2], "\(t[0]) | \(t[1])") }
}

@Test func tracking() {
    for case let run as [[Any]] in samples["tracker"]! {
        var tracker = SubtitleTracker()
        for step in run {
            #expect(tracker.feed(step[0] as! String, sure: (step[1] as! NSNumber).boolValue) == step[2] as? String)
        }
    }
}

@Test func choosingSubtitles() {
    for case let run as [[Any]] in samples["style"]! {
        var style = SubtitleStyle()
        for step in run {
            #expect(style.select(boxes(step[0]), gap: 1.2) == boxes(step[1]))
            if (step[2] as! NSNumber).boolValue { style.learn() }
        }
    }
}

@Test func splittingSpeech() {
    for case let run as [[Any]] in samples["sentences"]! {
        var sentences = Sentences()
        for step in run {
            let text = step[1] as! String
            let got = step[0] is String ? sentences.grow(text) : sentences.finish(text, goesOn: (step[0] as! NSNumber).boolValue)
            #expect([got.closed, got.live, sentences.settled] == step[2...].map { $0 as! String })
        }
    }
}

@Test func growingTranslation() {
    for case let run as [[Any]] in samples["growing"]! {
        var now = Growing(number: 1)
        for step in run {
            let (said, text, certain) = (step[0] as! String, step[1] as! String, step[2] as! String)
            #expect(now.begin(said) == step[4] as! String)
            #expect(now.behind(certain, said) == (step[5] as! NSNumber).boolValue)
            #expect(now.add(said, text, settled: (step[3] as! NSNumber).boolValue) == (step[6] as! NSNumber).boolValue)
            #expect(now.shown == step[7] as! String)
        }
    }
}

@Test func groupingLines() {
    for case let run as [[[Any]]] in samples["blocks"]! {
        let lines = run[0].map { l in Line(l[0] as! String, Box(l[1] as! Double, l[2] as! Double, l[3] as! Double, l[4] as! Double)) }
        let blocks = groupBlocks(lines)
        #expect(blocks.count == run[1].count)
        for (got, want) in zip(blocks, run[1]) {
            #expect(got.text == want[0] as! String)
            #expect(got.box == Box(want[1] as! Double, want[2] as! Double, want[3] as! Double, want[4] as! Double))
            #expect(abs(got.lineHeight - (want[5] as! Double)) < 1e-9)
        }
    }
}

@Test func completeSentences() {
    #expect(looksComplete("Where is everybody?”") && looksComplete("行こう。"))
    #expect(!looksComplete("as if it") && !looksComplete(""))
}

/// Màn hình giả 295×205: trang có chữ đứng yên, video có phần hình nhiễu và phần nền đứng yên, cửa sổ nổi có chữ luôn đổi.
private final class Screen {
    var random = SystemRandomNumberGenerator()
    var finder = VideoArea()
    var frame = 0
    let subtitle = (x: 60..<140, y: 118..<124)

    /// moving: phần đang chuyển động trong video. Phụ đề hiện 2 giây rồi tắt 2 giây, ngay từ khung đầu.
    func play(_ frames: Int, video: (x: Range<Int>, y: Range<Int>), moving: (x: Range<Int>, y: Range<Int>)? = nil, still: UInt8 = 0, scrolling: Bool = false, glow: Bool = false) {
        let moving = moving ?? video
        for turn in 0..<frames {
            frame += 1
            var bgr = [UInt8](repeating: 0, count: 295 * 205 * 3)
            for y in 0..<205 {
                for x in 0..<295 {
                    let p = (y * 295 + x) * 3, shift = scrolling ? turn * 7 : 0
                    var c: (UInt8, UInt8, UInt8)
                    if video.x ~= x && video.y ~= y {
                        c = (still, still, still)
                        if moving.x ~= x && moving.y ~= y { let v = UInt8.random(in: 20...250, using: &random); c = (v, v, v) }
                        if subtitle.x ~= x && subtitle.y ~= y && turn / 8 % 2 == 0 && (x / 2 + turn / 16) % 3 < 2 { c = (255, 255, 255) }
                    } else { c = ((y + shift) / 3 * 7 + x / 5 * 3) % 11 < 3 ? (230, 230, 230) : (15, 15, 15) }
                    if glow && turn % 2 == 1 && (130..<150) ~= y { c = (c.0 + 20, c.1 + 20, c.2 + 20) }
                    if (200..<290) ~= x && (170..<190) ~= y { c = (x + frame) % 5 == 0 ? (255, 255, 255) : (58, 22, 14) }
                    (bgr[p], bgr[p + 1], bgr[p + 2]) = c
                }
            }
            finder.feed(bgr, width: 295, height: 205, own: (14, 22, 58))
        }
    }

    func found(_ x: Range<Int>, _ y: Range<Int>) -> Bool {
        guard let b = finder.box else { return false }
        return abs(b.x0 * 295 - Double(x.lowerBound)) <= 3 && abs(b.x1 * 295 - Double(x.upperBound)) <= 3
            && abs(b.y0 * 205 - Double(y.lowerBound)) <= 3 && abs(b.y1 * 205 - Double(y.upperBound)) <= 3
    }

    func accepts(_ x: Range<Int>, _ y: Range<Int>) -> Bool {
        finder.maybeSubtitle(Box(Double(x.lowerBound) / 295, Double(y.lowerBound) / 205, Double(x.upperBound) / 295, Double(y.upperBound) / 205))
    }
    var readsSubtitle: Bool { accepts(subtitle.x, subtitle.y) }
    var readsPage: Bool { accepts(20..<120, 135..<141) || accepts(210..<280, 40..<46) }  // tiêu đề dưới video, cột gợi ý
}

@Test func findingTheVideo() {
    let screen = Screen()
    let page = (x: 10..<190, y: 20..<130), full = (x: 0..<295, y: 0..<205)
    screen.play(2, video: page)
    #expect(screen.finder.box == nil && !screen.readsPage)
    screen.play(6, video: page)
    #expect(screen.found(page.x, page.y) && screen.readsSubtitle && !screen.readsPage)
    screen.play(8, video: page, scrolling: true)  // cuộn trang một lúc rồi thôi
    screen.play(3, video: page)
    #expect(screen.readsSubtitle && !screen.readsPage)
    screen.play(30, video: page)
    #expect(screen.found(page.x, page.y))
    screen.play(2, video: full)
    #expect(screen.readsSubtitle)
    screen.play(16, video: full)
    #expect(screen.found(full.x, full.y) && screen.readsSubtitle)
    screen.play(16, video: page)  // thu nhỏ lại
    #expect(screen.readsSubtitle && !screen.readsPage)
    screen.play(40, video: page, moving: (page.x, 20..<110))  // phim có dải đen ở dưới
    #expect(screen.found(page.x, page.y))
}

@Test func guessingTheSpokenLanguage() {
    // Đo trên iPad Air 4: mỗi giọng được bốn bộ nghe (Anh, Nhật, Trung, Hàn) nghe thử.
    let codes = ["en-US", "ja-JP", "zh-CN", "ko-KR"]
    func guess(_ heard: [(Double, String)]) -> String? { spokenLanguage(zip(codes, heard).map { Trial(code: $0, text: $1.1, sure: $1.0) }) }
    #expect(guess([(0.83, "Good morning, everyone. Today we are"), (0.69, "Good Morning everyone today we are goingo tal"),
                   (0.87, "Good morning everone today we are going to talk abo"), (0.74, "Good morning eveyne oday we are going aka.")]) == "en-US")
    #expect(guess([(0.93, "It was founded more than 200."), (0.76, "goingo tーク about the histry of the City"), (0.84, "talk about the hitry"), (0.59, "sty of th t t s")]) == "en-US")
    #expect(guess([(0, ""), (0.95, "おはようございます。今日は街の歴史。"), (0.53, "我います"), (0, "")]) == "ja-JP")
    #expect(guess([(0.14, "Oh, ha yogo, zaimas."), (0.91, "おはようございます。今日は町の歴史についてお話しします。"), (0.75, "おいます今は街のにいてお話しますこの街は 20"), (0.55, "おこ20")]) == "ja-JP")
    #expect(guess([(0.26, "Jian Zhao, Xin Tian woman light hand."), (0, ""), (0.98, "大家早上好 ，今天我们来谈谈。"), (0.68, "天")]) == "zh-CN")
    #expect(guess([(0, ""), (0, ""), (0, ""), (0.94, "여러분 안녕하세요. 오늘은 이 도시의 역사에")]) == "ko-KR")
    #expect(Trial(code: "ja-JP", text: "グッドモーニング", sure: 1).score == 0)  // tiếng Anh do bộ nghe tiếng Nhật chép
    #expect(guess([(0, ""), (0, ""), (0, ""), (0, "")]) == nil && guess([(0.4, "Hm"), (0, ""), (0, ""), (0, "")]) == nil)
}

@Test func leavingALanguage() {
    #expect(ownPart("行ったことない福岡の方です。She'rankoka Inaki", of: "ja-JP") == "行ったことない福岡の方です。")
    #expect(ownPart("doニング", of: "ja-JP") == "" && ownPart("只有几户人家。 Goornone", of: "zh-CN") == "只有几户人家。")
    #expect(ownPart("Yeah, on TV.", of: "en-US") == "Yeah, on TV.")
    // Câu ngắn mới chỉ có chữ chưa chốt thì lúc rời đi vẫn phải khép được.
    var all = Sentences()
    _ = all.grow("ご存知ですか行ったことない福岡の方です。Sh")
    #expect(all.finish("ご存知ですか行ったことない福岡の方です。Sh", goesOn: false).closed == "ご存知ですか行ったことない福岡の方です。Sh")
}

@Test func soundSinceTheLanguageChanged() {
    // Mỗi đoạn dài nửa giây: 5 giây tiếng, im 0,5 giây, rồi lại có tiếng.
    var recent = Recent<Int>()
    for i in 0..<10 { recent.add(i, seconds: 0.5, loud: true) }
    recent.add(-1, seconds: 0.5, loud: false)
    for i in 10..<18 { recent.add(i, seconds: 0.5, loud: true) }
    #expect(recent.heard == 9)  // chỗ im không tính
    #expect(recent.since(3) == (Array(6..<18), 3) && recent.since(-1) == (Array(0..<18), 0) && recent.since(9) == ([], 9))
    for i in 18..<40 { recent.add(i, seconds: 0.5, loud: true) }
    #expect(recent.since(0) == (Array(16..<40), 8))   // chỉ giữ 12 giây
}

@Test func whereTheNewLanguageStarts() {
    // Bộ nghe tiếng Anh chép bừa đuôi câu tiếng Nhật, rồi mới tới câu tiếng Anh.
    let english = [("kind ", 0.3, 0.0, 0.4), ("of ", 0.6, 0.4, 0.6), ("hold ", 0.2, 0.6, 0.9), ("this. ", 0.3, 0.9, 1.4), ("Good ", 0.52, 1.4, 1.6),
                   ("morning, ", 0.53, 1.6, 2.0), ("everyone.", 0.82, 2.0, 2.5)]
    #expect(spokenStart(english, of: "en-US") == 1.4)
    let japanese = [("グッドモーニング", 0.8, 0.0, 0.9), ("Everyone", 0.7, 0.9, 1.8), ("今日", 0.95, 1.8, 2.1), ("は", 0.95, 2.1, 2.2), ("街", 0.9, 2.2, 2.4)]
    #expect(spokenStart(japanese, of: "ja-JP") == 1.8)
    #expect(spokenStart([("arso", 0.3, 3.6, 4.0), ("トンネル", 0.9, 4.0, 4.5), ("って", 0.9, 4.5, 4.9)], of: "ja-JP") == 4.0)
    #expect(spokenStart([("She ", 0.9, 1.9, 5.0), ("is ", 0.9, 5.0, 5.2)], of: "en-US") == 4.4)  // "She" bị kéo dài về trước
    #expect(spokenStart([("Oh, ", 0.3, 0.0, 0.5), ("hey.", 0.1, 0.5, 0.9)], of: "en-US") == nil)
}

@Test func titleLitByTheVideo() {
    // YouTube nền tối hắt màu của phim xuống tiêu đề ngay dưới video.
    let screen = Screen()
    let page = (x: 10..<190, y: 20..<130)
    var read = false
    for _ in 0..<12 {
        screen.play(3, video: page)
        read = screen.readsPage
    }
    #expect(!read)
    for _ in 0..<6 {
        screen.play(2, video: page, glow: true)
        #expect(screen.readsSubtitle && !screen.readsPage)
    }
}

@Test func subtitleOverStillScene() {
    // Chỉ một góc nhỏ chuyển động, phụ đề nằm trên nền đứng yên ở chỗ khác.
    let screen = Screen()
    let page = (x: 10..<190, y: 20..<130), head = (x: 130..<185, y: 25..<70)
    screen.play(20, video: page, moving: head, still: 90)
    #expect(screen.readsSubtitle && !screen.readsPage)
    screen.play(6, video: page, moving: head, still: 90)
    #expect(screen.readsSubtitle && !screen.readsPage)
}
