import XCTest
@testable import Earbrief

/// Tester-added checks for EAR-B28b: the tracker's invariant over many input sequences, the queue
/// against the real client (status codes end to end), session-gone cleanup, and edge cases.
final class TesterB28bTrackerTests: XCTestCase {
    /// A small deterministic generator, so a failure reproduces.
    struct LCG {
        var state: UInt64
        mutating func next() -> UInt64 {
            state = state &* 6364136223846793005 &+ 1442695040888963407
            return state >> 33
        }
        mutating func below(_ n: Int) -> Int { Int(next() % UInt64(n)) }
    }

    func tracker() -> ListenTracker {
        ListenTracker(
            chapters: [(0, 10), (10, 20), (20, 30)], episodeID: 3, now: { Date() }, makeID: { UUID() })
    }

    /// Never two starts without a closing event, and every closing event names the chapter that
    /// was open, over many realistic random sequences.
    func testStartAndCloseAlwaysPairUpOverRandomSequences() {
        for seed in 1...300 {
            var rng = LCG(state: UInt64(seed))
            var t = tracker()
            var position = 0.0
            var playing = false
            var all: [ListenEvent] = []
            for _ in 0..<60 {
                switch rng.below(6) {
                case 0:
                    if !playing { playing = true; all += t.resumed(at: position) }
                case 1:
                    if playing { all += t.paused(at: position); playing = false }
                case 2:
                    if playing, position < 29.5 {
                        position = min(29.5, position + 0.5 * Double(1 + rng.below(4)))
                        all += t.played(to: position)
                    }
                case 3:
                    position = Double(rng.below(301)) / 10
                    all += t.seeked(to: position)
                case 4:
                    if playing, position >= 20 {
                        position = 30
                        all += t.ended()
                        playing = false
                    }
                default:
                    if !playing { all += t.closed(at: position) }
                }
            }
            var open: Int?
            for event in all {
                if event.kind == .start {
                    XCTAssertNil(open, "seed \(seed): second start")
                    open = event.chapter
                } else {
                    XCTAssertEqual(open, event.chapter, "seed \(seed): \(event.kind) for a chapter not open")
                    open = nil
                }
                XCTAssertGreaterThanOrEqual(event.positionMs, 0)
                XCTAssertEqual(event.episodeID, 3)
            }
            XCTAssertEqual(Set(all.map(\.id)).count, all.count, "seed \(seed): ids repeat")
        }
    }

    /// A chapter jump while paused emits nothing; resuming starts the chapter landed in.
    func testChapterJumpWhilePausedThenResume() {
        var t = tracker()
        _ = t.resumed(at: 1)
        XCTAssertEqual(t.paused(at: 3).map(\.kind), [.stop])
        XCTAssertEqual(t.seeked(to: 20), [])
        let resumed = t.resumed(at: 20)
        XCTAssertEqual(resumed.map(\.kind), [.start])
        XCTAssertEqual(resumed.map(\.chapter), [2])
    }

    /// Playing straight through every chapter: start/complete pairs, then the last completes at the end.
    func testPlayThroughTheWholeEpisode() {
        var t = tracker()
        var out = t.resumed(at: 0)
        var p = 0.0
        while p < 29.5 { p += 0.5; out += t.played(to: p) }
        out += t.ended()
        XCTAssertEqual(
            out.map { "\($0.kind.rawValue) \($0.chapter)" },
            ["start 0", "complete 0", "start 1", "complete 1", "start 2", "complete 2"])
        XCTAssertEqual(out.last?.positionMs, 30000)
    }

    /// A time update while paused (AVPlayer reports one after a seek) is not playback.
    func testPlayedWhilePausedGivesNothing() {
        var t = tracker()
        _ = t.resumed(at: 8)
        _ = t.paused(at: 9)
        XCTAssertEqual(t.played(to: 15), [])
        XCTAssertEqual(t.closed(at: 15), [])
    }

    /// An episode with no chapters makes no events.
    func testNoChaptersNoEvents() {
        var t = ListenTracker(chapters: [], episodeID: 1, now: { Date() }, makeID: { UUID() })
        XCTAssertEqual(t.resumed(at: 0), [])
        XCTAssertEqual(t.played(to: 5), [])
        XCTAssertEqual(t.seeked(to: 1), [])
        XCTAssertEqual(t.ended(), [])
        XCTAssertEqual(t.closed(at: 1), [])
    }
}

/// The queue over the real APIClient and a stub URLProtocol: each status does what the spec says.
final class TesterB28bQueueClientTests: XCTestCase {
    var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    func queue(status: Int, token: String? = "tok", file: String) -> ListenQueue {
        StubProtocol.install { _ in .init(status: status, body: #"{"accepted":0,"duplicates":0,"rejected":0}"#) }
        let client = APIClient(
            baseURL: URL(string: "https://api.example.test")!, tokens: MemoryTokenStore(token: token),
            session: StubProtocol.session())
        return ListenQueue(api: client, fileURL: dir.appendingPathComponent(file))
    }

    func testStatusesThroughTheRealClient() async {
        let cases: [(Int, Bool)] = [(200, false), (422, false), (429, true), (500, true), (503, true), (404, false)]
        for (status, kept) in cases {
            let q = queue(status: status, file: "q\(status).json")
            q.enqueue(ListenQueueTests.events(1...3))
            await q.flush()
            XCTAssertEqual(q.pending.count, kept ? 3 : 0, "status \(status)")
            XCTAssertEqual(StubProtocol.sent.count, 1, "status \(status): one request, no retry loop")
            XCTAssertEqual(
                StubProtocol.sent.first?.request.value(forHTTPHeaderField: "Authorization"), "Bearer tok")
        }
    }

    func testTransportFailureKeepsTheEvents() async {
        StubProtocol.install { _ in .init(status: 0, error: URLError(.notConnectedToInternet)) }
        let client = APIClient(
            baseURL: URL(string: "https://api.example.test")!, tokens: MemoryTokenStore(token: "tok"),
            session: StubProtocol.session())
        let q = ListenQueue(api: client, fileURL: dir.appendingPathComponent("t.json"))
        q.enqueue(ListenQueueTests.events(1...3))
        await q.flush()
        XCTAssertEqual(q.pending.count, 3)
    }

    func testNoSessionClearsWithoutTheNetwork() async {
        let q = queue(status: 200, token: nil, file: "n.json")
        q.enqueue(ListenQueueTests.events(1...3))
        await q.flush()
        XCTAssertEqual(q.pending, [])
        XCTAssertEqual(StubProtocol.sent.count, 0)
    }

    /// Events enqueued while a flush is in flight are kept and sent by the same flush.
    func testEventsAddedDuringAFlushAreSentToo() async {
        let api = FakeAPI()
        let gate = AsyncGate()
        api.listenHook = { await gate.wait() }
        let q = ListenQueue(api: api, fileURL: dir.appendingPathComponent("d.json"))
        q.enqueue(ListenQueueTests.events(1...3))
        let running = Task { await q.flush() }
        await gate.waitUntilWaiting()
        q.enqueue(ListenQueueTests.events(4...5))
        gate.open()
        await running.value
        XCTAssertEqual(q.pending, [])
        XCTAssertEqual(api.listenSent.map { $0.map(\.positionMs) }, [[1, 2, 3], [4, 5]])
    }

    /// A 200 drops exactly the batch sent, not events added meanwhile, and the file matches.
    func testAFailureAfterAPartialFlushKeepsTheRestOnDisk() async {
        let api = FakeAPI()
        api.listenResults = [
            .success(ListenEventsReply(accepted: 100, duplicates: 0, rejected: 0)), .failure(APIError.server(502)),
        ]
        let file = dir.appendingPathComponent("p.json")
        let q = ListenQueue(api: api, fileURL: file)
        q.enqueue(ListenQueueTests.events(1...150))
        await q.flush()
        XCTAssertEqual(q.pending.map(\.positionMs), Array(101...150))
        let reread = ListenQueue(api: api, fileURL: file)
        XCTAssertEqual(reread.pending.map(\.positionMs), Array(101...150))
    }
}

/// The session the server no longer knows (launch check gets 404) clears the queue and downloads.
@MainActor
final class TesterB28bSessionTests: XCTestCase {
    var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    func testSessionGoneAtLaunchClearsLocalData() async throws {
        let episodes = dir.appendingPathComponent("Episodes")
        try FileManager.default.createDirectory(at: episodes, withIntermediateDirectories: true)
        try Data("x".utf8).write(to: episodes.appendingPathComponent("9.mp3"))
        let downloads = DownloadStore(directory: episodes)
        XCTAssertNotNil(downloads.localURL(for: 9))

        let api = FakeAPI()
        api.listenResults = [.failure(APIError.transport)]
        api.meResult = .failure(APIError.notFound)
        let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        queue.enqueue([ListenQueueTests.event(1)])
        let services = PlayerServices(api: api, queue: queue, downloads: downloads)
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        auth.onSessionEnd = { services.clearLocalData() }
        await auth.start()

        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertEqual(queue.pending, [])
        XCTAssertNil(downloads.localURL(for: 9))
    }

    /// A failed sign-out-free error (transport at launch) keeps the queue and downloads.
    func testTransportAtLaunchKeepsLocalData() async {
        let api = FakeAPI()
        api.listenResults = [.failure(APIError.transport)]
        api.meResult = .failure(APIError.transport)
        let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q2.json"))
        queue.enqueue([ListenQueueTests.event(1)])
        let services = PlayerServices(
            api: api, queue: queue, downloads: DownloadStore(directory: dir.appendingPathComponent("E")))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        auth.onSessionEnd = { services.clearLocalData() }
        await auth.start()
        XCTAssertEqual(queue.pending.count, 1)
    }

    /// EI-11: a queue whose every send fails does not change playback.
    func testFailingQueueDoesNotTouchPlayback() async {
        let api = FakeAPI()
        api.episodeResult = .success(sampleDetail())
        api.listenResults = [.failure(APIError.server(500))]
        let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q3.json"))
        let player = FakeAudioPlayer()
        let model = PlayerModel(
            episodeID: 5, api: api, player: player, sink: queue,
            downloads: DownloadStore(directory: dir.appendingPathComponent("E3")),
            nowPlaying: FakeNowPlaying(), remote: FakeRemote(),
            makeTracker: { d in
                ListenTracker(chapters: d.segments.map { ($0.start, $0.end) }, episodeID: d.id, now: { Date() }, makeID: { UUID() })
            })
        await model.open()
        model.pause()
        await queue.lastFlushTask?.value
        model.play()
        XCTAssertTrue(model.isPlaying)
        XCTAssertNil(model.message)
        XCTAssertEqual(player.calls.filter { $0 == "play" }.count, 2)
    }

    /// Previous chapter in the first chapter restarts it; a seek is clamped to 0.
    func testPreviousInFirstChapterAndNegativeSeek() async {
        let api = FakeAPI()
        api.episodeResult = .success(sampleDetail())
        let model = PlayerModel(
            episodeID: 5, api: api, player: FakeAudioPlayer(), sink: RecordingSink(),
            downloads: DownloadStore(directory: dir.appendingPathComponent("E4")),
            nowPlaying: FakeNowPlaying(), remote: FakeRemote(),
            makeTracker: { d in
                ListenTracker(chapters: d.segments.map { ($0.start, $0.end) }, episodeID: d.id, now: { Date() }, makeID: { UUID() })
            })
        await model.open()
        model.timeUpdated(1)
        model.previousChapter()
        XCTAssertEqual(model.position, 0)
        model.timeUpdated(5)
        model.skipBack()
        XCTAssertEqual(model.position, 0)
    }
}
