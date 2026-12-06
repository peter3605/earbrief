import XCTest
@testable import Earbrief

/// B28b fix round 1: the lifecycle contract in docs/specs/listen-events.md.
@MainActor
final class FixRound1Tests: XCTestCase {
    var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    func tracker(_ d: EpisodeDetail) -> ListenTracker {
        ListenTracker(
            chapters: d.segments.map { ($0.start, $0.end) }, episodeID: d.id,
            now: { Date(timeIntervalSince1970: 1_800_000_000) }, makeID: { UUID() })
    }

    func model(
        api: FakeAPI = FakeAPI(), sink: any ListenEventSink = RecordingSink(),
        player: FakeAudioPlayer = FakeAudioPlayer(), remote: FakeRemote = FakeRemote()
    ) -> PlayerModel {
        api.episodeResult = .success(sampleDetail())
        return PlayerModel(
            episodeID: 5, api: api, player: player, sink: sink,
            downloads: DownloadStore(directory: dir.appendingPathComponent("Episodes")),
            nowPlaying: FakeNowPlaying(), remote: remote, makeTracker: { self.tracker($0) })
    }

    // MARK: stale time updates

    func testStaleUpdateAfterABackwardSeekIsIgnored() async {
        let sink = RecordingSink()
        let m = model(sink: sink)
        await m.open()
        m.timeUpdated(0.5)
        m.timeUpdated(1)
        // Jump forward into chapter 2 (the seek sets the position), then back into chapter 0.
        m.seek(to: 22)
        m.timeUpdated(22.5)
        m.seek(to: 2)
        let before = sink.events.count
        m.timeUpdated(23)  // the old playhead, delivered late
        XCTAssertEqual(m.position, 2)
        XCTAssertEqual(sink.events.count, before)
        m.timeUpdated(2.5)
        XCTAssertEqual(m.position, 2.5)
    }

    // MARK: closed

    func testControlsDoNothingOnceClosed() async {
        let sink = RecordingSink()
        let player = FakeAudioPlayer()
        let remote = FakeRemote()
        let m = model(sink: sink, player: player, remote: remote)
        await m.open()
        m.close()
        let events = sink.events.count
        let calls = player.calls
        m.play(); m.pause(); m.seek(to: 12); m.skipForward(); m.nextChapter(); m.setRate(2)
        m.handle(.play); m.timeUpdated(0.5); m.itemEnded(); m.playbackFailed()
        XCTAssertEqual(sink.events.count, events)
        XCTAssertEqual(player.calls, calls)
        XCTAssertNil(m.message)
    }

    // MARK: sign-out

    func testClearLocalDataClosesThePlayerFirstSoNoEventSurvives() async {
        let api = FakeAPI()
        let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        let m = model(api: api, sink: queue)
        let services = PlayerServices(
            api: api, queue: queue, downloads: DownloadStore(directory: dir.appendingPathComponent("E")))
        services.activate(m)
        await m.open()
        m.timeUpdated(0.5)
        XCTAssertFalse(queue.pending.isEmpty)
        services.clearLocalData()
        m.close()  // what a disappearing view would do afterwards
        XCTAssertEqual(queue.pending, [])
    }

    func testActivatingANewEpisodeClosesThePrevious() async {
        let sink = RecordingSink()
        let first = model(sink: sink)
        let second = model(sink: RecordingSink())
        let api = FakeAPI()
        let services = PlayerServices(
            api: api, queue: ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json")),
            downloads: DownloadStore(directory: dir.appendingPathComponent("E")))
        services.activate(first)
        await first.open()
        services.activate(second)
        XCTAssertTrue(sink.events.contains { $0.kind == .stop })
        let calls = sink.events.count
        first.play()
        XCTAssertEqual(sink.events.count, calls)
    }

    // MARK: interruptions and failures

    func testResumesAfterAnInterruptionOnlyWhenTheSystemPaused() async {
        let player = FakeAudioPlayer()
        let m = model(player: player)
        await m.open()
        player.onSystemPause?(true)
        XCTAssertFalse(m.isPlaying)
        player.onSystemResume?()
        XCTAssertTrue(m.isPlaying)

        // A pause by the listener is not undone.
        m.pause()
        player.onSystemResume?()
        XCTAssertFalse(m.isPlaying)

        // Paused by the listener, then an interruption: still not resumed.
        m.play()
        m.pause()
        player.onSystemPause?(true)
        player.onSystemResume?()
        XCTAssertFalse(m.isPlaying)
    }

    func testAMidStreamFailureShowsASentenceAndPauses() async {
        let player = FakeAudioPlayer()
        let m = model(player: player)
        await m.open()
        player.onFailed?()
        XCTAssertFalse(m.isPlaying)
        XCTAssertNotNil(m.message)
    }

    // MARK: launch flush

    func testNothingFlushesUntilTheSessionBegins() async {
        let api = FakeAPI()
        api.listenResults = [.success(ListenEventsReply(accepted: 1, duplicates: 0, rejected: 0))]
        let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        queue.enqueue([ListenQueueTests.event(1)])
        XCTAssertNil(queue.lastFlushTask)
        let services = PlayerServices(
            api: api, queue: queue, downloads: DownloadStore(directory: dir.appendingPathComponent("E")))
        services.sessionBegan(reachability: nil)
        XCTAssertNotNil(queue.lastFlushTask)
    }

    // MARK: downloads after clear

    func testADownloadFinishingAfterRemoveAllWritesNothing() async {
        let started = expectation(description: "request started")
        let release = DispatchSemaphore(value: 0)
        StubProtocol.install { _ in
            started.fulfill()
            release.wait()
            return .init(status: 200, body: "audio")
        }
        let episodes = dir.appendingPathComponent("Episodes")
        let store = DownloadStore(directory: episodes, session: StubProtocol.session())
        let running = Task { await store.download(episodeID: 5, from: "https://example.test/a.mp3") }
        await fulfillment(of: [started], timeout: 10)
        store.removeAll()
        release.signal()
        await running.value
        XCTAssertNil(store.localURL(for: 5))
        XCTAssertEqual(store.state(for: 5), DownloadState.none)
        XCTAssertFalse(FileManager.default.fileExists(atPath: episodes.path))
    }
}
