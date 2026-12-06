import XCTest
@testable import Earbrief

/// B28b fix round 2: the jump-guard resync, `played(to:)` across chapter ends, the strong current
/// player and the route-change pause (docs/specs/listen-events.md, "Lifecycle").
@MainActor
final class FixRound2Tests: XCTestCase {
    var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    func model(
        sink: any ListenEventSink = RecordingSink(), player: FakeAudioPlayer = FakeAudioPlayer(),
        nowPlaying: FakeNowPlaying = FakeNowPlaying()
    ) -> PlayerModel {
        let api = FakeAPI()
        api.episodeResult = .success(sampleDetail())
        return PlayerModel(
            episodeID: 5, api: api, player: player, sink: sink,
            downloads: DownloadStore(directory: dir.appendingPathComponent("Episodes")),
            nowPlaying: nowPlaying, remote: FakeRemote(),
            makeTracker: { d in
                ListenTracker(
                    chapters: d.segments.map { ($0.start, $0.end) }, episodeID: d.id,
                    now: { Date(timeIntervalSince1970: 1_800_000_000) }, makeID: { UUID() })
            })
    }

    func flat(_ events: [ListenEvent]) -> [String] {
        events.map { "\($0.kind.rawValue) \($0.chapter) @\($0.positionMs)" }
    }

    // MARK: jump guard resync

    func testTwoAgreeingDroppedUpdatesResync() async {
        let m = model()
        await m.open()
        m.timeUpdated(0.5)
        m.timeUpdated(3)
        XCTAssertEqual(m.position, 0.5, "one big jump is dropped")
        m.timeUpdated(3.5)
        XCTAssertEqual(m.position, 3.5)
        m.timeUpdated(4)
        XCTAssertEqual(m.position, 4)
    }

    func testResyncAcrossAChapterEndCompletesAndStarts() async {
        let sink = RecordingSink()
        let m = model(sink: sink)
        await m.open()
        m.timeUpdated(0.5)
        m.timeUpdated(9.4)
        m.timeUpdated(9.8)
        m.timeUpdated(11.5)
        m.timeUpdated(11.9)
        XCTAssertEqual(m.position, 11.9)
        XCTAssertEqual(
            flat(sink.events), ["start 0 @0", "complete 0 @11900", "start 1 @11900"])
        m.timeUpdated(12)
        XCTAssertEqual(m.position, 12)
    }

    func testABackwardPairGivesSkipThenStart() async {
        let sink = RecordingSink()
        let m = model(sink: sink)
        await m.open()
        m.timeUpdated(0.5)
        m.seek(to: 15)
        let before = sink.events.count
        m.timeUpdated(5)
        XCTAssertEqual(m.position, 15)
        m.timeUpdated(5.3)
        XCTAssertEqual(m.position, 5.3)
        XCTAssertEqual(flat(Array(sink.events.dropFirst(before))), ["skip 1 @15000", "start 0 @5300"])
    }

    func testNoResyncAcrossASeek() async {
        let sink = RecordingSink()
        let m = model(sink: sink)
        await m.open()
        m.timeUpdated(0.5)
        m.timeUpdated(1)
        m.timeUpdated(25)  // dropped and remembered
        m.seek(to: 5)
        let before = sink.events.count
        m.timeUpdated(25.4)  // stale stream, within the limit of the old drop
        XCTAssertEqual(m.position, 5)
        XCTAssertEqual(sink.events.count, before)
    }

    func testOneStaleUpdateAfterASeekIsStillDropped() async {
        let sink = RecordingSink()
        let m = model(sink: sink)
        await m.open()
        m.seek(to: 2)
        let before = sink.events.count
        m.timeUpdated(23)
        XCTAssertEqual(m.position, 2)
        XCTAssertEqual(sink.events.count, before)
        m.timeUpdated(2.5)
        XCTAssertEqual(m.position, 2.5)
    }

    // MARK: tracker across chapter ends

    func testPlayedToAcrossThreeChapterEnds() {
        var t = ListenTracker(
            chapters: [(0, 10), (10, 20), (20, 30), (30, 40)], episodeID: 7,
            now: { Date(timeIntervalSince1970: 1_800_000_000) }, makeID: { UUID() })
        _ = t.resumed(at: 0)
        _ = t.played(to: 5)
        XCTAssertEqual(
            flat(t.played(to: 35)),
            [
                "complete 0 @35000", "start 1 @10000", "complete 1 @20000", "start 2 @20000",
                "complete 2 @30000", "start 3 @35000",
            ])
    }

    // MARK: services and system pauses

    func testClosingCurrentWorksAfterTheModelWouldHaveBeenFreed() async {
        let player = FakeAudioPlayer()
        let nowPlaying = FakeNowPlaying()
        let api = FakeAPI()
        let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        let services = PlayerServices(
            api: api, queue: queue, downloads: DownloadStore(directory: dir.appendingPathComponent("E")))
        do {
            let m = model(player: player, nowPlaying: nowPlaying)
            services.activate(m)
            await m.open()
        }
        services.closeCurrent()
        XCTAssertTrue(player.calls.contains("stop"))
        XCTAssertEqual(nowPlaying.cleared, 1)
    }

    func testARouteChangePauseIsNotResumedBySystemResume() async {
        let player = FakeAudioPlayer()
        let m = model(player: player)
        await m.open()
        player.onSystemPause?(false)
        XCTAssertFalse(m.isPlaying)
        let plays = player.calls.filter { $0 == "play" }.count
        player.onSystemResume?()
        XCTAssertFalse(m.isPlaying)
        XCTAssertEqual(player.calls.filter { $0 == "play" }.count, plays)
    }
}
