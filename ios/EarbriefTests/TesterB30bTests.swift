import XCTest
@testable import Earbrief

/// Tester-added checks for EAR-B30b (docs/specs/segment-why.md, "B30b: iOS").
@MainActor
final class TesterB30bTests: XCTestCase {
    private func why(outlets: [WhyOutlet] = [], sources: Int = 2, recorded: Bool = true,
                     exploration: Bool = false, reasons: [String] = []) -> SegmentWhy {
        SegmentWhy(outlets: outlets, independentSources: sources, exploration: exploration,
                   reasons: reasons, recorded: recorded)
    }

    /// A whole episode reply, as the server sends it, through the client's own decoder: the open
    /// and close carry `why: null`, one story has a full `why`, and one (an older cached reply)
    /// has no `why` key at all.
    func testEpisodeReplyDecodesThroughTheClientDecoder() throws {
        let json = """
        {"id":7,"date":"2026-12-09","title":"Wed","duration_s":40,
         "audio_url":"https://example.test/a.mp3","chapters_url":"https://example.test/c.json",
         "segments":[
          {"segment_id":null,"title":"Open","start_s":0,"end_s":10,"rating":null,"source":null,"why":null},
          {"segment_id":11,"title":"One","start_s":10,"end_s":20,"rating":1,"source":null,
           "why":{"outlets":[{"name":"Reuters","url":"https://reuters.test/a"}],"independent_sources":3,
                  "exploration":false,"reasons":["Matches your interest in Space."],"recorded":true,
                  "future_field":"ignored"}},
          {"segment_id":12,"title":"Two","start_s":20,"end_s":30,"rating":null,"source":null},
          {"segment_id":null,"title":"Close","start_s":30,"end_s":40,"rating":null,"source":null,"why":null}
         ]}
        """
        let d = try APIClient.decoder.decode(EpisodeDetail.self, from: Data(json.utf8))
        XCTAssertEqual(d.segments.map { $0.why != nil }, [false, true, false, false])
        let w = try XCTUnwrap(d.segments[1].why)
        XCTAssertEqual(w.independentSources, 3)
        XCTAssertEqual(w.outlets, [WhyOutlet(name: "Reuters", url: "https://reuters.test/a")])
        XCTAssertEqual(d.segments[1].rating, 1)
        XCTAssertEqual(WhyContent(w).sourcesLine, "Backed by 3 independent sources")
    }

    /// The client's keys match the server's `WhyOut` and `OutletOut` schemas in docs/api/openapi.json.
    func testWhyKeysMatchTheOpenAPISchema() throws {
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "openapi", withExtension: "json"))
        let json = try XCTUnwrap(try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        let schemas = try XCTUnwrap((json["components"] as? [String: Any])?["schemas"] as? [String: Any])
        func props(_ name: String) throws -> Set<String> {
            let s = try XCTUnwrap(schemas[name] as? [String: Any], name)
            return Set(try XCTUnwrap(s["properties"] as? [String: Any], name).keys)
        }
        let whyKeys: [SegmentWhy.CodingKeys] = [.outlets, .independentSources, .exploration, .reasons, .recorded]
        XCTAssertEqual(Set(whyKeys.map(\.stringValue)), try props("WhyOut"))
        XCTAssertTrue(try props("SegmentOut").contains(Segment.CodingKeys.why.stringValue))
        XCTAssertEqual(try props("OutletOut"), ["name", "url"])
        // Encoding a WhyOutlet gives exactly the schema's keys too.
        let encoded = try JSONSerialization.jsonObject(
            with: JSONEncoder().encode(WhyOutlet(name: "A", url: "https://a.test"))) as? [String: Any]
        XCTAssertEqual(Set((encoded ?? [:]).keys), ["name", "url"])
    }

    func testOnlyHttpAndHttpsWithAHostBecomeLinks() {
        let cases: [(String?, Bool)] = [
            ("https://a.test/x", true), ("HTTPS://A.TEST/x", true), ("http://b.test", true),
            ("JavaScript:alert(1)", false), ("javascript://a.test/%0Aalert(1)", false),
            ("data:text/html,<script>alert(1)</script>", false), ("ftp://a.test/f", false),
            ("mailto:x@a.test", false), ("file:///etc/passwd", false), ("", false),
            ("not a url", false), (nil, false),
        ]
        for (raw, linked) in cases {
            XCTAssertEqual(WhyContent.link(raw) != nil, linked, String(describing: raw))
        }
    }

    func testOutletNamesAndOrderSurviveWithoutLinks() {
        let c = WhyContent(why(outlets: [WhyOutlet(name: "<script>x</script>", url: "javascript:x"),
                                         WhyOutlet(name: "B", url: "https://b.test")]))
        XCTAssertEqual(c.outlets.map(\.name), ["<script>x</script>", "B"])
        XCTAssertNil(c.outlets[0].url)
        XCTAssertEqual(c.outlets[1].url, URL(string: "https://b.test"))
    }

    func testNotRecordedComesWithTheExplorationReasonAndNoOtherText() {
        let c = WhyContent(why(sources: 0, recorded: false, exploration: true,
                               reasons: ["Picked to widen your mix."]))
        XCTAssertEqual(c.reasons, ["Picked to widen your mix."])
        XCTAssertEqual(c.notRecorded, WhyContent.notRecordedSentence)
        XCTAssertNil(c.sourcesLine)
        // Exploration does not invent a reason when the server sent none.
        XCTAssertEqual(WhyContent(why(exploration: true, reasons: [])).reasons, [])
    }

    func testSourcesLineForOtherCounts() {
        XCTAssertNil(WhyContent(why(sources: -1)).sourcesLine)
        XCTAssertEqual(WhyContent(why(sources: 2)).sourcesLine, "Backed by 2 independent sources")
    }

    /// The check reads the loaded episode only: false before it loads, no extra API or player call,
    /// no listen event, and position and play state unchanged.
    func testHasWhyIsPureAndFalseBeforeLoad() async {
        let w = why()
        let detail = EpisodeDetail(
            id: 9, date: "2026-12-09", title: "Wed", durationSeconds: 30,
            audioURL: "https://example.test/a.mp3", chaptersURL: "https://example.test/c.json",
            segments: [
                Segment(segmentID: nil, title: "Open", start: 0, end: 10, rating: nil, source: nil),
                Segment(segmentID: 201, title: "Story", start: 10, end: 20, rating: nil, source: nil, why: w),
                Segment(segmentID: 202, title: "Untold", start: 20, end: 30, rating: nil, source: nil),
            ])
        let helper = PlayerModelTests()
        try? helper.setUpWithError()
        defer { helper.tearDown() }
        let r = helper.rig(detail: detail)
        XCTAssertFalse(r.model.hasWhy(chapter: 1))
        XCTAssertTrue(r.api.episodeCalls.isEmpty)
        await r.model.open()
        let apiCalls = r.api.episodeCalls, playerCalls = r.player.calls, events = r.sink.events.count
        let position = r.model.position, playing = r.model.isPlaying
        XCTAssertEqual((-1...3).map { r.model.hasWhy(chapter: $0) }, [false, false, true, false, false])
        XCTAssertEqual(r.api.episodeCalls, apiCalls)
        XCTAssertTrue(r.api.rateSent.isEmpty)
        XCTAssertEqual(r.player.calls, playerCalls)
        XCTAssertEqual(r.sink.events.count, events)
        XCTAssertEqual(r.model.position, position)
        XCTAssertEqual(r.model.isPlaying, playing)
    }

    /// Story segments with the same title still get distinct sheet ids.
    func testSegmentIDsAreDistinctForTheSheet() {
        let a = Segment(segmentID: 1, title: "Same", start: 10, end: 20, rating: nil, source: nil, why: why())
        let b = Segment(segmentID: 2, title: "Same", start: 20, end: 30, rating: nil, source: nil, why: why())
        XCTAssertNotEqual(a.id, b.id)
    }
}
