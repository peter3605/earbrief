import XCTest
@testable import Earbrief

@MainActor
final class WhyTests: XCTestCase {
    private func decode(_ json: String) throws -> Segment {
        try JSONDecoder().decode(Segment.self, from: Data(json.utf8))
    }

    private func why(outlets: [WhyOutlet] = [], sources: Int = 2, recorded: Bool = true,
                     exploration: Bool = false, reasons: [String] = []) -> SegmentWhy {
        SegmentWhy(outlets: outlets, independentSources: sources, exploration: exploration,
                   reasons: reasons, recorded: recorded)
    }

    func testDecodesFullWhy() throws {
        let s = try decode("""
        {"segment_id":1,"title":"T","start_s":0,"end_s":5,"rating":null,"source":null,
         "why":{"outlets":[{"name":"A","url":"https://a.test/x"},{"name":"B","url":null}],
                "independent_sources":2,"exploration":true,"reasons":["r1","r2"],"recorded":false}}
        """)
        XCTAssertEqual(s.why?.outlets, [WhyOutlet(name: "A", url: "https://a.test/x"), WhyOutlet(name: "B", url: nil)])
        XCTAssertEqual(s.why?.independentSources, 2)
        XCTAssertEqual(s.why?.exploration, true)
        XCTAssertEqual(s.why?.reasons, ["r1", "r2"])
        XCTAssertEqual(s.why?.recorded, false)
    }

    func testNullAndMissingWhyAreNil() throws {
        XCTAssertNil(try decode(#"{"segment_id":null,"title":"T","start_s":0,"end_s":5,"rating":null,"source":null,"why":null}"#).why)
        XCTAssertNil(try decode(#"{"segment_id":null,"title":"T","start_s":0,"end_s":5,"rating":null,"source":null}"#).why)
    }

    func testTwoOutletsGiveTwoLinks() {
        let c = WhyContent(why(outlets: [WhyOutlet(name: "A", url: "https://a.test/x"),
                                         WhyOutlet(name: "B", url: "http://b.test/y")]))
        XCTAssertEqual(c.outlets.map(\.name), ["A", "B"])
        XCTAssertEqual(c.outlets.compactMap(\.url).count, 2)
    }

    func testUnsafeAndNullURLsGiveNoLink() {
        let c = WhyContent(why(outlets: [WhyOutlet(name: "A", url: "javascript:alert(1)"),
                                         WhyOutlet(name: "B", url: nil),
                                         WhyOutlet(name: "C", url: "https:///nohost"),
                                         WhyOutlet(name: "D", url: "/relative")]))
        XCTAssertEqual(c.outlets.count, 4)
        XCTAssertTrue(c.outlets.allSatisfy { $0.url == nil })
    }

    func testSourcesLine() {
        XCTAssertNil(WhyContent(why(sources: 0)).sourcesLine)
        XCTAssertEqual(WhyContent(why(sources: 1)).sourcesLine, "Backed by 1 source")
        XCTAssertEqual(WhyContent(why(sources: 3)).sourcesLine, "Backed by 3 independent sources")
    }

    func testNotRecorded() {
        XCTAssertNil(WhyContent(why(recorded: true)).notRecorded)
        let c = WhyContent(why(recorded: false, exploration: true, reasons: ["An exploration pick."]))
        XCTAssertEqual(c.reasons, ["An exploration pick."])
        XCTAssertEqual(c.notRecorded, "The reasons weren't recorded for this episode.")
        XCTAssertEqual(WhyContent(why(recorded: false)).reasons, [])
    }

    func testReasonsPassThroughInOrder() {
        XCTAssertEqual(WhyContent(why(reasons: ["z", "a", "m"])).reasons, ["z", "a", "m"])
    }

    func testOnlyStoryChaptersOfferTheButton() async {
        let w = why()
        let detail = EpisodeDetail(
            id: 5, date: "2026-12-05", title: "Friday", durationSeconds: 40,
            audioURL: "https://example.test/a.mp3", chaptersURL: "https://example.test/c.json",
            segments: [
                Segment(segmentID: nil, title: "Open", start: 0, end: 10, rating: nil, source: nil),
                Segment(segmentID: 101, title: "One", start: 10, end: 20, rating: nil, source: nil, why: w),
                Segment(segmentID: 102, title: "Two", start: 20, end: 30, rating: nil, source: nil, why: w),
                Segment(segmentID: nil, title: "Close", start: 30, end: 40, rating: nil, source: nil),
            ])
        let helper = PlayerModelTests()
        try? helper.setUpWithError()
        let r = helper.rig(detail: detail)
        await r.model.open()
        XCTAssertEqual((0...4).map { r.model.hasWhy(chapter: $0) }, [false, true, true, false, false])
        XCTAssertEqual(r.player.calls, ["rate 1.0", "play"])  // checking changes no player state
    }
}
