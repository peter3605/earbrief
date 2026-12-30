import XCTest
@testable import Earbrief

/// Tester, B28b fix round 1: the parts of "Lifecycle (B28b fix round 1)" in
/// docs/specs/listen-events.md that FixRound1Tests leaves open.
@MainActor
final class TesterB28bRound2Tests: XCTestCase {
    var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    func model(
        api: FakeAPI = FakeAPI(), sink: any ListenEventSink = RecordingSink(),
        player: FakeAudioPlayer = FakeAudioPlayer(), remote: FakeRemote = FakeRemote()
    ) -> PlayerModel {
        api.episodeResult = .success(sampleDetail())
        return PlayerModel(
            episodeID: 5, api: api, player: player, sink: sink,
            downloads: DownloadStore(directory: dir.appendingPathComponent("Episodes")),
            nowPlaying: FakeNowPlaying(), remote: remote,
            makeTracker: { d in
                ListenTracker(
                    chapters: d.segments.map { ($0.start, $0.end) }, episodeID: d.id,
                    now: { Date(timeIntervalSince1970: 1_800_000_000) }, makeID: { UUID() })
            })
    }

    func services(_ api: FakeAPI, _ queue: ListenQueue) -> PlayerServices {
        PlayerServices(api: api, queue: queue, downloads: DownloadStore(directory: dir.appendingPathComponent("E")))
    }

    // MARK: the jump guard: 0.5 s x rate + 1 s

    func testJumpGuardLimitIsHalfASecondTimesRatePlusOne() async {
        let sink = RecordingSink()
        let m = model(sink: sink)
        await m.open()
        m.timeUpdated(1.5)              // exactly 0.5 x 1 + 1: accepted
        XCTAssertEqual(m.position, 1.5)
        m.timeUpdated(3.1)              // 1.6 s at rate 1: dropped
        XCTAssertEqual(m.position, 1.5)
        m.setRate(2)
        m.timeUpdated(3.4)              // 1.9 s at rate 2 (limit 2 s): accepted
        XCTAssertEqual(m.position, 3.4)
        m.timeUpdated(11)               // a stale forward jump past chapter 0's end: dropped
        XCTAssertEqual(m.position, 3.4)
        XCTAssertEqual(sink.events.map(\.kind), [.start], "a dropped update reaches no tracker")
    }

    // MARK: closed means inert

    func testEveryControlIsInertOnceClosed() async {
        let api = FakeAPI()
        let sink = RecordingSink()
        let player = FakeAudioPlayer()
        let remote = FakeRemote()
        let m = model(api: api, sink: sink, player: player, remote: remote)
        await m.open()
        player.onSystemPause?(true)
        m.close()
        let events = sink.events.map(\.kind)
        XCTAssertEqual(events.filter { $0 == .stop }.count, 1)
        let calls = player.calls
        m.close()
        m.skipBack(); m.previousChapter(); m.jump(toChapter: 2); m.togglePlay()
        m.handle(.toggle); m.handle(.seek(20)); m.handle(.nextChapter)
        player.onSystemResume?()
        await m.rate(chapter: 1, value: 1)
        XCTAssertEqual(sink.events.map(\.kind), events, "no event after close, and one stop only")
        XCTAssertEqual(player.calls, calls)
        XCTAssertFalse(m.isPlaying)
        XCTAssertTrue(api.rateSent.isEmpty)
        XCTAssertEqual(remote.removed, 1)
    }

    func testOpeningTheSameEpisodeAgainDoesNotCloseIt() async {
        let api = FakeAPI()
        api.episodeResult = .success(sampleDetail())
        api.listenResults = [.failure(APIError.transport)]  // the queue keeps every event
        let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        let s = ShellPorts().services(api: api, queue: queue, directory: dir)
        await s.open(episodeID: 5).value
        let m = s.current
        await s.open(episodeID: 5).value
        XCTAssertTrue(s.current === m)
        XCTAssertEqual(m?.isPlaying, true)
        XCTAssertEqual(queue.pending.map(\.kind), [.start])
        s.closeCurrent()
        XCTAssertEqual(queue.pending.map(\.kind), [.start, .stop])
    }

    // MARK: session end

    func testClearWithAPausedPlayerLeavesNothingQueuedOrOnDisk() async {
        let api = FakeAPI()
        api.listenResults = [.failure(APIError.transport)]
        let file = dir.appendingPathComponent("q.json")
        let queue = ListenQueue(api: api, fileURL: file)
        api.episodeResult = .success(sampleDetail())
        let s = ShellPorts().services(api: api, queue: queue, directory: dir)
        await s.open(episodeID: 5).value
        let m = s.current!
        m.timeUpdated(1)
        m.pause()
        await queue.lastFlushTask?.value
        XCTAssertFalse(queue.pending.isEmpty)
        s.clearLocalData()
        await queue.lastFlushTask?.value
        XCTAssertEqual(queue.pending, [])
        XCTAssertEqual(ListenQueue(api: api, fileURL: file).pending, [], "nothing persisted for the next session")
        m.play()
        XCTAssertEqual(queue.pending, [], "the closed player makes no more events")
    }

    func testSessionFlushesOncePerSessionAndAgainAfterSignIn() async {
        let api = FakeAPI()
        let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        let s = services(api, queue)
        s.sessionBegan(reachability: nil)
        let first = queue.lastFlushTask
        XCTAssertNotNil(first)
        s.sessionBegan(reachability: nil)   // HomeView's .task runs again
        XCTAssertEqual(queue.lastFlushTask, first)
        s.clearLocalData()                  // sign-out
        s.sessionBegan(reachability: nil)   // the next sign-in
        XCTAssertNotEqual(queue.lastFlushTask, first)
    }

    // MARK: downloads after clear

    func testADownloadAfterRemoveAllStillWorks() async throws {
        StubProtocol.install { _ in .init(status: 200, body: "audio") }
        let episodes = dir.appendingPathComponent("Episodes")
        let store = DownloadStore(directory: episodes, session: StubProtocol.session())
        store.removeAll()
        await store.download(episodeID: 7, from: "https://example.test/a.mp3")
        XCTAssertEqual(store.state(for: 7), .downloaded)
        let local = try XCTUnwrap(store.localURL(for: 7))
        XCTAssertEqual(try String(contentsOf: local, encoding: .utf8), "audio")
    }
}
