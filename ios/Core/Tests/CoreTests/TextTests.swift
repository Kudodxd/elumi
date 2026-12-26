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
