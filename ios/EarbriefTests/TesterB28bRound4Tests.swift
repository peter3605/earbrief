import XCTest
@testable import Earbrief

/// Tester, B28b fix round 3: the gap rule in docs/specs/listen-events.md (`ListenTracker`). A
/// position at or after a chapter's `end_s` and before the next `start_s` belongs to the next
/// chapter for `played`, `seeked` and `resumed`. Every fixture here has gaps, as real episodes do
/// (tts.GAP_MS = 600 ms).
@MainActor
final class TesterB28bRound4Tests: XCTestCase {
    /// 0-10, gap, 10.6-20, gap, 20.6-30.
    static let gapped: [(Double, Double)] = [(0, 10), (10.6, 20), (20.6, 30)]

    var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    func tracker(_ chapters: [(Double, Double)] = gapped) -> ListenTracker {
        ListenTracker(
            chapters: chapters.map { (start: $0.0, end: $0.1) }, episodeID: 7,
            now: { Date(timeIntervalSince1970: 1_800_000_000) }, makeID: { UUID() })
    }

    func flat(_ events: [ListenEvent]) -> [String] {
        events.map { "\($0.kind.rawValue) \($0.chapter) @\($0.positionMs)" }
    }

    // MARK: resumed

    func testResumingInAGapStartsTheNextChapter() {
        var t = tracker()
        XCTAssertEqual(flat(t.resumed(at: 10.3)), ["start 1 @10300"])
        XCTAssertEqual(flat(t.played(to: 10.8)), [], "entering chapter 1 itself gives nothing more")
        XCTAssertEqual(flat(t.played(to: 20.2)), ["complete 1 @20200", "start 2 @20200"])
    }

    func testResumingExactlyAtAChapterEndStartsTheNextChapter() {
        var t = tracker()
        XCTAssertEqual(flat(t.resumed(at: 10)), ["start 1 @10000"])
        XCTAssertEqual(flat(t.played(to: 10.5)), [])
    }

    func testPauseAndResumeInAGapStopThenStartTheNextChapter() {
        var t = tracker()
        var out = t.resumed(at: 9)
        out += t.played(to: 9.5)
        out += t.played(to: 10.1)
        out += t.paused(at: 10.1)
        out += t.resumed(at: 10.1)
        out += t.played(to: 10.6)
        out += t.played(to: 11.1)
        XCTAssertEqual(
            flat(out),
            ["start 0 @9000", "complete 0 @10100", "start 1 @10100", "stop 1 @10100", "start 1 @10100"])
    }

    /// Paused before the end; a time update while paused lands in the gap. Resuming there must
    /// start chapter 1, and must not complete chapter 0 (it was stopped, not completed).
    func testPausedBeforeTheEndThenResumedInTheGapStartsTheNextChapter() {
        var t = tracker()
        var out = t.resumed(at: 9)
        out += t.played(to: 9.8)
        out += t.paused(at: 9.8)
        out += t.played(to: 10.2)
        out += t.resumed(at: 10.2)
        out += t.played(to: 10.7)
        XCTAssertEqual(flat(out), ["start 0 @9000", "stop 0 @9800", "start 1 @10200"])
    }

    // MARK: seeked

    func testASeekIntoTheGapAfterTheCurrentChapterSkipsItAndStartsTheNext() {
        var t = tracker()
        var out = t.resumed(at: 0)
        out += t.played(to: 3)
        out += t.seeked(to: 10.3)
        out += t.played(to: 10.8)
        out += t.played(to: 19.9)
        out += t.played(to: 20.4)
        XCTAssertEqual(
            flat(out),
            ["start 0 @0", "skip 0 @3000", "start 1 @10300", "complete 1 @20400", "start 2 @20400"])
    }

    func testASeekWithinTheGapOfTheOpenChapterGivesNothing() {
        var t = tracker()
        _ = t.resumed(at: 9.8)
        XCTAssertEqual(flat(t.played(to: 10.2)), ["complete 0 @10200", "start 1 @10200"])
        XCTAssertEqual(flat(t.seeked(to: 10.5)), [], "the gap already belongs to chapter 1")
        XCTAssertEqual(flat(t.seeked(to: 15)), [])
        XCTAssertEqual(t.openChapter, 1)
    }

    func testASeekBackIntoAnEarlierGapSkipsAndStartsTheChapterAfterIt() {
        var t = tracker()
        _ = t.resumed(at: 25)
        XCTAssertEqual(flat(t.seeked(to: 10.2)), ["skip 2 @25000", "start 1 @10200"])
        XCTAssertEqual(flat(t.seeked(to: 9.5)), ["skip 1 @10200", "start 0 @9500"])
        XCTAssertEqual(flat(t.played(to: 10.1)), ["complete 0 @10100", "start 1 @10100"])
    }

    func testASeekIntoAGapWhilePausedGivesNothingAndResumeStartsTheNext() {
        var t = tracker()
        _ = t.resumed(at: 2)
        XCTAssertEqual(flat(t.paused(at: 2)), ["stop 0 @2000"])
        XCTAssertEqual(flat(t.seeked(to: 20.3)), [])
        XCTAssertEqual(flat(t.resumed(at: 20.3)), ["start 2 @20300"])
        XCTAssertEqual(flat(t.played(to: 20.8)), [])
    }

    // MARK: played across several gaps

    func testPlayedAcrossTwoChapterEndsWithGapsLandingInASecondGap() {
        var t = tracker()
        _ = t.resumed(at: 9.9)
        XCTAssertEqual(
            flat(t.played(to: 20.3)),
            ["complete 0 @20300", "start 1 @10600", "complete 1 @20000", "start 2 @20300"])
        XCTAssertEqual(flat(t.played(to: 20.8)), [])
        XCTAssertEqual(flat(t.ended()), ["complete 2 @30000"])
    }

    func testPlayingThroughAGappedEpisodeInHalfSecondStepsCompletesEachChapterOnce() {
        var t = tracker()
        var out = t.resumed(at: 0)
        var p = 0.0
        while p < 30 { p += 0.5; out += t.played(to: p) }
        out += t.ended()
        XCTAssertEqual(
            out.map { "\($0.kind.rawValue) \($0.chapter)" },
            ["start 0", "complete 0", "start 1", "complete 1", "start 2", "complete 2"])
    }

    // MARK: invariant over random inputs, with gaps

    /// Over seeded random inputs on gapped chapters: while playing, the open chapter after every
    /// `played`, `seeked` or `resumed` is the chapter the gap rule gives; never two starts without a
    /// close between; every close names the open chapter; no chapter is completed twice without a
    /// start between.
    func testTheOpenChapterFollowsTheGapRuleOverRandomSequences() {
        let chapters: [(Double, Double)] = [(0, 10), (10.6, 20), (20.6, 30), (30.6, 31), (31.6, 40)]
        func rule(_ p: Double) -> Int {
            chapters.firstIndex(where: { p < $0.1 }) ?? chapters.count - 1
        }
        var rng = SplitMix(seed: 20261206)
        for _ in 0..<300 {
            var t = tracker(chapters)
            var playing = false
            var pos = 0.0
            var open: Int?
            for _ in 0..<60 {
                let input = rng.next() % 6
                var events: [ListenEvent] = []
                switch input {
                case 0:
                    pos = Double(rng.next() % 4100) / 100
                    events = t.seeked(to: pos)
                case 1, 2, 3:
                    pos = min(41, pos + [0.5, 0.5, 0.6, 1.1, 3][Int(rng.next() % 5)])
                    events = t.played(to: pos)
                case 4:
                    if playing { events = t.paused(at: pos) } else { events = t.resumed(at: pos) }
                    playing.toggle()
                default:
                    // The item ends only after playing up to its end.
                    pos = 40
                    events = t.played(to: pos) + t.ended(); playing = false
                }
                for e in events {
                    if e.kind == .start {
                        XCTAssertNil(open, "two starts without a close")
                        open = e.chapter
                    } else {
                        XCTAssertEqual(open, e.chapter, "a close names the open chapter")
                        open = nil
                    }
                }
                XCTAssertEqual(t.openChapter, open)
                if playing {
                    XCTAssertEqual(t.openChapter, rule(pos), "open chapter at \(pos) after input \(input)")
                }
            }
        }
    }

    // MARK: through PlayerModel

    func gappedDetail() -> EpisodeDetail {
        EpisodeDetail(
            id: 5, date: "2026-12-05", title: "Friday", durationSeconds: 30,
            audioURL: "https://example.test/audio/5.mp3?sig=secret", chaptersURL: "https://example.test/c.json",
            segments: [
                Segment(segmentID: nil, title: "Open", start: 0, end: 10, rating: nil, source: nil),
                Segment(segmentID: 101, title: "Story one", start: 10.6, end: 20, rating: nil, source: nil),
                Segment(segmentID: 102, title: "Story two", start: 20.6, end: 30, rating: nil, source: nil),
            ])
    }

    func gappedModel(sink: RecordingSink) -> PlayerModel {
        let api = FakeAPI()
        api.episodeResult = .success(gappedDetail())
        return PlayerModel(
            episodeID: 5, api: api, player: FakeAudioPlayer(), sink: sink,
            downloads: DownloadStore(directory: dir.appendingPathComponent("Episodes")),
            nowPlaying: FakeNowPlaying(), remote: FakeRemote(),
            makeTracker: { d in
                ListenTracker(
                    chapters: d.segments.map { ($0.start, $0.end) }, episodeID: d.id,
                    now: { Date(timeIntervalSince1970: 1_800_000_000) }, makeID: { UUID() })
            })
    }

    func testThePlayerSendsOneCompleteAndOneStartPerGapAtHalfSecondUpdates() async {
        let sink = RecordingSink()
        let model = gappedModel(sink: sink)
        await model.open()
        XCTAssertTrue(model.isPlaying)
        // Updates at 0.3, 0.8, ... so 10.3 and 20.3 land in the gaps.
        for n in 0...42 { model.timeUpdated(0.3 + Double(n) * 0.5) }
        model.pause()
        XCTAssertEqual(
            sink.events.map { "\($0.kind.rawValue) \($0.chapter) @\($0.positionMs)" },
            ["start 0 @0", "complete 0 @10300", "start 1 @10300", "complete 1 @20300", "start 2 @20300",
             "stop 2 @21300"])
    }

    func testAPlayerSeekIntoAGapSkipsAndStartsTheNextChapter() async {
        let sink = RecordingSink()
        let model = gappedModel(sink: sink)
        await model.open()
        model.timeUpdated(0.5)
        model.timeUpdated(1)
        model.seek(to: 10.3)
        model.timeUpdated(10.8)
        model.pause()
        model.play()
        XCTAssertEqual(
            sink.events.map { "\($0.kind.rawValue) \($0.chapter) @\($0.positionMs)" },
            ["start 0 @0", "skip 0 @1000", "start 1 @10300", "stop 1 @10800", "start 1 @10800"])
    }
}

/// A small seeded generator so the random sequences are the same on every run.
struct SplitMix {
    var state: UInt64
    init(seed: UInt64) { state = seed }
    mutating func next() -> UInt64 {
        state &+= 0x9E37_79B9_7F4A_7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        return z ^ (z >> 31)
    }
}
