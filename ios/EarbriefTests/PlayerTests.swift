import XCTest
@testable import Earbrief

@MainActor
final class FakeAudioPlayer: AudioPlayer {
    var onTime: ((Double) -> Void)?
    var onEnded: (() -> Void)?
    var onFailed: (() -> Void)?
    var onSystemPause: ((Bool) -> Void)?
    var onSystemResume: (() -> Void)?
    var loaded: [URL] = []
    var calls: [String] = []
    var rate = 0.0
    func load(_ url: URL) { loaded.append(url) }
    func play() { calls.append("play") }
    func pause() { calls.append("pause") }
    func seek(to seconds: Double) { calls.append("seek \(seconds)") }
    func setRate(_ rate: Double) { self.rate = rate; calls.append("rate \(rate)") }
    func stop() { calls.append("stop") }
}

@MainActor
final class FakeNowPlaying: NowPlaying {
    var shown: [NowPlayingInfo] = []
    var cleared = 0
    func show(_ info: NowPlayingInfo) { shown.append(info) }
    func clear() { cleared += 1 }
}

@MainActor
final class FakeRemote: RemoteCommands {
    var handler: ((RemoteCommand) -> Void)?
    var removed = 0
    func install(_ handler: @escaping (RemoteCommand) -> Void) { self.handler = handler }
    func remove() { removed += 1; handler = nil }
    func send(_ command: RemoteCommand) { handler?(command) }
}

final class RecordingSink: ListenEventSink, @unchecked Sendable {
    private let lock = NSLock()
    private var all: [ListenEvent] = []
    private var pauses = 0
    var events: [ListenEvent] { lock.withLock { all } }
    var pauseCount: Int { lock.withLock { pauses } }
    func enqueue(_ events: [ListenEvent]) { lock.withLock { all += events } }
    @discardableResult func didPause() -> Task<Void, Never> { lock.withLock { pauses += 1 }; return Task {} }
}

/// Chapters: 0 the open (no segment), 1 and 2 stories.
func sampleDetail(rating2: Int? = 1) -> EpisodeDetail {
    EpisodeDetail(
        id: 5, date: "2026-12-05", title: "Friday", durationSeconds: 30,
        audioURL: "https://example.test/audio/5.mp3?sig=secret", chaptersURL: "https://example.test/c.json",
        segments: [
            Segment(segmentID: nil, title: "Open", start: 0, end: 10, rating: nil, source: nil),
            Segment(segmentID: 101, title: "Story one", start: 10, end: 20, rating: nil, source: nil),
            Segment(segmentID: 102, title: "Story two", start: 20, end: 30, rating: rating2, source: nil),
        ])
}

@MainActor
final class PlayerModelTests: XCTestCase {
    var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    struct Rig {
        let model: PlayerModel
        let api: FakeAPI
        let player: FakeAudioPlayer
        let sink: RecordingSink
        let now: FakeNowPlaying
        let remote: FakeRemote
        let downloads: DownloadStore
    }

    func rig(detail: EpisodeDetail = sampleDetail(), downloads: DownloadStore? = nil) -> Rig {
        let api = FakeAPI()
        api.episodeResult = .success(detail)
        let player = FakeAudioPlayer(), sink = RecordingSink(), now = FakeNowPlaying(), remote = FakeRemote()
        let store = downloads ?? DownloadStore(directory: dir.appendingPathComponent("Episodes"))
        let model = PlayerModel(
            episodeID: detail.id, api: api, player: player, sink: sink, downloads: store,
            nowPlaying: now, remote: remote,
            makeTracker: { d in
                ListenTracker(
                    chapters: d.segments.map { ($0.start, $0.end) }, episodeID: d.id,
                    now: { Date(timeIntervalSince1970: 1_800_000_000) }, makeID: { UUID() })
            })
        return Rig(model: model, api: api, player: player, sink: sink, now: now, remote: remote, downloads: store)
    }

    /// Continuous playback up to `target`: one update a second, as the periodic observer gives.
    func advance(_ model: PlayerModel, to target: Double) {
        var t = model.position
        while t + 1 < target { t += 1; model.timeUpdated(t) }
        model.timeUpdated(target)
    }

    func kinds(_ sink: RecordingSink) -> [String] { sink.events.map { "\($0.kind.rawValue) \($0.chapter)" } }

    func testOpenStreamsAndStarts() async {
        let r = rig()
        await r.model.open()
        XCTAssertEqual(r.player.loaded, [URL(string: sampleDetail().audioURL)!])
        XCTAssertTrue(r.model.isPlaying)
        XCTAssertEqual(r.player.calls, ["rate 1.0", "play"])
        XCTAssertEqual(kinds(r.sink), ["start 0"])
        XCTAssertFalse(r.model.playingLocalFile)
    }

    func testPlayPause() async {
        let r = rig()
        await r.model.open()
        advance(r.model, to: 4)
        r.model.togglePlay()
        XCTAssertFalse(r.model.isPlaying)
        XCTAssertEqual(r.player.calls.last, "pause")
        XCTAssertEqual(r.sink.pauseCount, 1)
        r.model.togglePlay()
        XCTAssertTrue(r.model.isPlaying)
        XCTAssertEqual(kinds(r.sink), ["start 0", "stop 0", "start 0"])
    }

    func testBack15AndForward30() async {
        let r = rig()
        await r.model.open()
        advance(r.model, to: 5)
        r.model.skipForward()
        XCTAssertEqual(r.model.position, 30)  // clamped to the end
        r.model.seek(to: 12)
        r.model.skipForward()
        XCTAssertEqual(r.model.position, 30)
        r.model.seek(to: 22)
        r.model.skipBack()
        XCTAssertEqual(r.model.position, 7)
        XCTAssertTrue(r.player.calls.contains("seek 7.0"))
    }

    func testChapterControls() async {
        let r = rig()
        await r.model.open()
        advance(r.model, to: 2)
        r.model.nextChapter()
        XCTAssertEqual(r.model.position, 10)
        XCTAssertEqual(r.model.currentChapter, 1)
        r.model.timeUpdated(11)
        r.model.previousChapter()   // within 3 s of the start: the one before
        XCTAssertEqual(r.model.position, 0)
        r.model.seek(to: 17)        // the scrubber
        r.model.timeUpdated(17)
        r.model.previousChapter()   // far into it: its own start
        XCTAssertEqual(r.model.position, 10)
        r.model.jump(toChapter: 2)  // a chapter tap
        XCTAssertEqual(r.model.position, 20)
        r.model.nextChapter()       // none after the last
        XCTAssertEqual(r.model.position, 20)
        r.model.seek(to: 15)
        XCTAssertEqual(r.model.currentChapter, 1)
        XCTAssertEqual(
            r.sink.events.map { "\($0.kind.rawValue) \($0.chapter) @\($0.positionMs)" },
            ["start 0 @0", "skip 0 @2000", "start 1 @10000", "skip 1 @11000", "start 0 @0",
             "skip 0 @0", "start 1 @17000", "skip 1 @10000", "start 2 @20000", "skip 2 @20000",
             "start 1 @15000"])
    }

    func testSpeeds() async {
        let r = rig()
        await r.model.open()
        for speed in PlayerModel.speeds {
            r.model.setRate(speed)
            XCTAssertEqual(r.player.rate, speed)
            XCTAssertEqual(r.model.rate, speed)
        }
        r.model.setRate(3)
        XCTAssertEqual(r.model.rate, 2)
    }

    func testDownloadedFileIsPlayedInPreference() async throws {
        let store = DownloadStore(directory: dir.appendingPathComponent("Episodes"))
        let file = dir.appendingPathComponent("Episodes/5.mp3")
        try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data("x".utf8).write(to: file)
        let r = rig(downloads: store)
        await r.model.open()
        XCTAssertEqual(r.player.loaded, [file])
        XCTAssertTrue(r.model.playingLocalFile)
    }

    func testNowPlayingInfo() async {
        let r = rig()
        await r.model.open()
        XCTAssertEqual(
            r.now.shown.last,
            NowPlayingInfo(title: "Friday", chapter: "Open", elapsed: 0, duration: 30, rate: 1))
        r.model.setRate(1.5)
        advance(r.model, to: 12)
        XCTAssertEqual(
            r.now.shown.last,
            NowPlayingInfo(title: "Friday", chapter: "Story one", elapsed: 10, duration: 30, rate: 1.5))  // refreshed as chapter 1 began
        r.model.pause()
        XCTAssertEqual(r.now.shown.last?.rate, 0)
        XCTAssertEqual(r.now.shown.last?.elapsed, 12)
        r.model.close()
        XCTAssertEqual(r.now.cleared, 1)
    }

    func testRemoteCommands() async {
        let r = rig()
        await r.model.open()
        r.remote.send(.pause)
        XCTAssertFalse(r.model.isPlaying)
        r.remote.send(.play)
        XCTAssertTrue(r.model.isPlaying)
        r.remote.send(.toggle)
        XCTAssertFalse(r.model.isPlaying)
        r.remote.send(.toggle)
        r.remote.send(.skipForward)
        XCTAssertEqual(r.model.position, 30)
        r.remote.send(.skipBack)
        XCTAssertEqual(r.model.position, 15)
        r.remote.send(.previousChapter)
        XCTAssertEqual(r.model.position, 10)
        r.remote.send(.nextChapter)
        XCTAssertEqual(r.model.position, 20)
        r.remote.send(.seek(3))
        XCTAssertEqual(r.model.position, 3)
        r.model.close()
        XCTAssertEqual(r.remote.removed, 1)
    }

    func testSystemPauseAndFailure() async {
        let r = rig()
        await r.model.open()
        r.player.onSystemPause?(true)
        XCTAssertFalse(r.model.isPlaying)
        r.model.play()
        r.player.onFailed?()
        XCTAssertFalse(r.model.isPlaying)
        XCTAssertEqual(r.model.message, "Can't reach earbrief. Check your connection.")
    }

    func testOpenFailureShowsASentence() async {
        let r = rig()
        r.api.episodeResult = .failure(APIError.transport)
        await r.model.open()
        XCTAssertEqual(r.model.message, "Can't reach earbrief. Check your connection.")
        XCTAssertTrue(r.player.loaded.isEmpty)
    }

    func testEventsReachTheQueueThroughTheWholeListen() async {
        let r = rig()
        await r.model.open()
        advance(r.model, to: 9.5)
        r.model.timeUpdated(10.5)          // chapter 0 complete, chapter 1 start
        r.model.seek(to: 25)               // skip 1, start 2
        advance(r.model, to: 29.9)
        r.player.onEnded?()                // complete 2
        XCTAssertEqual(kinds(r.sink), ["start 0", "complete 0", "start 1", "skip 1", "start 2", "complete 2"])
        XCTAssertEqual(r.sink.events.map(\.positionMs), [0, 10500, 10500, 10500, 25000, 30000])
        XCTAssertFalse(r.model.isPlaying)
        r.model.play()   // from the end: starts again from the top
        XCTAssertEqual(r.model.position, 0)
        r.model.close()
        XCTAssertEqual(kinds(r.sink).suffix(2), ["start 0", "stop 0"])
        XCTAssertTrue(r.sink.pauseCount >= 2)
    }

    func testEventsReachARealQueue() async throws {
        let api = FakeAPI()
        api.listenResults = [.failure(APIError.transport)]
        let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        let player = FakeAudioPlayer()
        let detailAPI = FakeAPI()
        detailAPI.episodeResult = .success(sampleDetail())
        let model = PlayerModel(
            episodeID: 5, api: detailAPI, player: player, sink: queue,
            downloads: DownloadStore(directory: dir.appendingPathComponent("E")),
            nowPlaying: FakeNowPlaying(), remote: FakeRemote(),
            makeTracker: { d in
                ListenTracker(chapters: d.segments.map { ($0.start, $0.end) }, episodeID: d.id, now: { Date() }, makeID: { UUID() })
            })
        await model.open()
        model.timeUpdated(3)
        model.pause()
        await queue.lastFlushTask?.value
        XCTAssertEqual(queue.pending.map(\.kind), [.start, .stop])
        XCTAssertEqual(api.listenSent.count, 1)
    }

    // MARK: thumbs

    func testThumbsOnlyForChaptersWithASegmentID() async {
        let r = rig()
        await r.model.open()
        XCTAssertFalse(r.model.canRate(chapter: 0))
        XCTAssertTrue(r.model.canRate(chapter: 1))
        XCTAssertTrue(r.model.canRate(chapter: 2))
        XCTAssertFalse(r.model.canRate(chapter: 3))
        await r.model.rate(chapter: 0, value: 1)
        XCTAssertTrue(r.api.rateSent.isEmpty)
    }

    func testThumbsShowTheCurrentRatingAndCallRate() async {
        let r = rig()
        await r.model.open()
        XCTAssertNil(r.model.rating(ofChapter: 1))
        XCTAssertEqual(r.model.rating(ofChapter: 2), 1)
        await r.model.rate(chapter: 1, value: -1)
        XCTAssertEqual(r.model.rating(ofChapter: 1), -1)
        XCTAssertEqual(r.api.rateSent.count, 1)
        XCTAssertEqual(r.api.rateSent[0].episodeID, 5)
        XCTAssertEqual(r.api.rateSent[0].segmentID, 101)
        XCTAssertEqual(r.api.rateSent[0].rating, -1)
    }

    func testThumbFailureRevertsAndShowsTheSentence() async {
        let r = rig()
        await r.model.open()
        r.api.rateResult = .failure(APIError.rateLimited)
        await r.model.rate(chapter: 2, value: -1)
        XCTAssertEqual(r.model.rating(ofChapter: 2), 1)
        XCTAssertEqual(r.model.message, "Too many tries. Wait an hour and try again.")
        await r.model.rate(chapter: 1, value: 1)
        XCTAssertNil(r.model.rating(ofChapter: 1))
    }
}
