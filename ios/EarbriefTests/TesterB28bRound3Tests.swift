import XCTest
@testable import Earbrief

/// Tester, B28b round 3: `played(to:)` at the edges (gaps between chapters, the last chapter,
/// positions past the end), the resync at the end of an episode, odd time values, and the
/// route-change pause (docs/specs/listen-events.md, "Lifecycle").
@MainActor
final class TesterB28bRound3Tests: XCTestCase {
    var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    func tracker(_ chapters: [(Double, Double)]) -> ListenTracker {
        ListenTracker(
            chapters: chapters.map { (start: $0.0, end: $0.1) }, episodeID: 7,
            now: { Date(timeIntervalSince1970: 1_800_000_000) }, makeID: { UUID() })
    }

    func flat(_ events: [ListenEvent]) -> [String] {
        events.map { "\($0.kind.rawValue) \($0.chapter) @\($0.positionMs)" }
    }

    func kinds(_ events: [ListenEvent]) -> [String] {
        events.map { "\($0.kind.rawValue) \($0.chapter)" }
    }

    func model(sink: any ListenEventSink = RecordingSink(), player: FakeAudioPlayer = FakeAudioPlayer())
        -> PlayerModel
    {
        let api = FakeAPI()
        api.episodeResult = .success(sampleDetail())
        return PlayerModel(
            episodeID: 5, api: api, player: player, sink: sink,
            downloads: DownloadStore(directory: dir.appendingPathComponent("Episodes")),
            nowPlaying: FakeNowPlaying(), remote: FakeRemote(),
            makeTracker: { d in
                ListenTracker(
                    chapters: d.segments.map { ($0.start, $0.end) }, episodeID: d.id,
                    now: { Date(timeIntervalSince1970: 1_800_000_000) }, makeID: { UUID() })
            })
    }

    // MARK: played(to:) edges

    /// Real episodes have a 600 ms gap between chapters (src/earbrief/tts.py GAP_MS), and the
    /// adapter reports every 0.5 s, so an update lands in the gap. Crossing chapter 0's end must
    /// complete it once and then start chapter 1, never complete it twice or start it again.
    func testAGapBetweenChaptersCompletesTheChapterOnce() {
        var t = tracker([(0, 10), (10.6, 20), (20.6, 30)])
        var events = t.resumed(at: 0)
        for p in [9.5, 10.1, 10.6, 11.1, 11.6] { events += t.played(to: p) }
        XCTAssertEqual(kinds(events), ["start 0", "complete 0", "start 1"])
    }

    func testPlayedPastTheEndFromTheFirstChapterCompletesEveryChapterButTheLast() {
        var t = tracker([(0, 10), (10, 20), (20, 30)])
        _ = t.resumed(at: 0)
        XCTAssertEqual(
            flat(t.played(to: 31)),
            ["complete 0 @31000", "start 1 @10000", "complete 1 @20000", "start 2 @31000"])
        XCTAssertEqual(t.openChapter, 2)
        XCTAssertEqual(flat(t.played(to: 32)), [], "the last chapter ends only with the item")
        XCTAssertEqual(flat(t.ended()), ["complete 2 @30000"])
        XCTAssertEqual(flat(t.ended()), [], "nothing open after the end")
    }

    func testPlayedInTheLastChapterAndBeyondGivesNothing() {
        var t = tracker([(0, 10), (10, 20)])
        _ = t.resumed(at: 15)
        XCTAssertEqual(t.played(to: 19).count, 0)
        XCTAssertEqual(t.played(to: 20).count, 0)
        XCTAssertEqual(t.played(to: 1_000_000).count, 0)
        XCTAssertEqual(t.openChapter, 1)
    }

    func testPlayedAcrossManyChaptersIsBoundedAndPaired() {
        let chapters = (0..<500).map { (Double($0) * 2, Double($0) * 2 + 2) }
        var t = tracker(chapters)
        _ = t.resumed(at: 0)
        let events = t.played(to: 10_000)
        XCTAssertEqual(events.count, 2 * 499)
        for (i, pair) in stride(from: 0, to: events.count, by: 2).enumerated() {
            XCTAssertEqual(events[pair].kind, .complete)
            XCTAssertEqual(events[pair].chapter, i)
            XCTAssertEqual(events[pair + 1].kind, .start)
            XCTAssertEqual(events[pair + 1].chapter, i + 1)
        }
    }

    func testPlayedWhilePausedOrClosedGivesNothing() {
        var t = tracker([(0, 10), (10, 20), (20, 30)])
        _ = t.resumed(at: 0)
        _ = t.paused(at: 5)
        XCTAssertEqual(t.played(to: 25).count, 0)
        _ = t.resumed(at: 5)
        _ = t.closed(at: 6)
        XCTAssertEqual(t.played(to: 25).count, 0)
    }

    // MARK: jump guard edges

    func testNonFiniteTimeUpdatesAreDroppedWithoutEvents() async {
        let sink = RecordingSink()
        let m = model(sink: sink)
        await m.open()
        m.timeUpdated(1)
        let before = sink.events.count
        m.timeUpdated(.nan); m.timeUpdated(.nan)
        m.timeUpdated(.infinity); m.timeUpdated(.infinity)
        XCTAssertEqual(m.position, 1)
        XCTAssertEqual(sink.events.count, before)
        m.timeUpdated(1.5)
        XCTAssertEqual(m.position, 1.5)
    }

    func testResyncPastTheEndThenEndedCompletesTheLastChapterOnce() async {
        let sink = RecordingSink()
        let m = model(sink: sink)
        await m.open()
        m.timeUpdated(0.5)
        m.timeUpdated(29.5)
        m.timeUpdated(29.9)
        XCTAssertEqual(m.position, 29.9)
        m.itemEnded()
        XCTAssertEqual(
            kinds(sink.events),
            ["start 0", "complete 0", "start 1", "complete 1", "start 2", "complete 2"])
    }

    func testResyncScalesWithRate() async {
        let m = model()
        await m.open()
        m.setRate(2)
        m.timeUpdated(0.5)
        m.timeUpdated(4)  // 3.5 away, past the limit of 2: dropped
        XCTAssertEqual(m.position, 0.5)
        m.timeUpdated(5.9)  // 1.9 from the drop, within 2: resync
        XCTAssertEqual(m.position, 5.9)
    }

    // MARK: route change

    func testAfterARouteChangeTheListenerCanPlayAndALaterInterruptionStillResumes() async {
        let player = FakeAudioPlayer()
        let m = model(player: player)
        await m.open()
        player.onSystemPause?(false)
        player.onSystemPause?(true)  // already paused: must not turn the pause resumable
        player.onSystemResume?()
        XCTAssertFalse(m.isPlaying)
        m.play()
        XCTAssertTrue(m.isPlaying)
        player.onSystemPause?(true)
        XCTAssertFalse(m.isPlaying)
        player.onSystemResume?()
        XCTAssertTrue(m.isPlaying)
    }
}
