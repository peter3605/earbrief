import XCTest
@testable import Earbrief

/// Input sequences against the exact events (kind, chapter, position in ms), per decision 0018.
final class ListenTrackerTests: XCTestCase {
    struct E: Equatable, CustomStringConvertible {
        let kind: ListenKind; let chapter: Int; let ms: Int
        var description: String { "\(kind) \(chapter) @\(ms)" }
    }
    static func e(_ kind: ListenKind, _ chapter: Int, _ ms: Int) -> E { E(kind: kind, chapter: chapter, ms: ms) }
    func flat(_ events: [ListenEvent]) -> [E] { events.map { E(kind: $0.kind, chapter: $0.chapter, ms: $0.positionMs) } }

    /// Three chapters: 0-10, 10-20, 20-30.
    func tracker(ids: IDs = IDs(), clock: Clock = Clock()) -> ListenTracker {
        ListenTracker(
            chapters: [(0, 10), (10, 20), (20, 30)], episodeID: 7,
            now: { clock.next() }, makeID: { ids.next() })
    }

    final class IDs: @unchecked Sendable {
        private let lock = NSLock(); private var n = 0
        var made: [UUID] = []
        func next() -> UUID {
            lock.withLock {
                n += 1
                let id = UUID(uuidString: String(format: "00000000-0000-0000-0000-%012d", n))!
                made.append(id)
                return id
            }
        }
    }
    final class Clock: @unchecked Sendable {
        private let lock = NSLock(); private var n = 0
        func next() -> Date { lock.withLock { n += 1; return Date(timeIntervalSince1970: 1_800_000_000 + Double(n)) } }
    }

    func testPlayThroughTwoChapters() {
        var t = tracker()
        var out = flat(t.resumed(at: 0))
        out += flat(t.played(to: 5))
        out += flat(t.played(to: 9.5))
        out += flat(t.played(to: 10.0))
        out += flat(t.played(to: 12))
        XCTAssertEqual(out, [Self.e(.start, 0, 0), Self.e(.complete, 0, 10000), Self.e(.start, 1, 10000)])
    }

    func testPauseThenResumeStopsThenStartsSameChapter() {
        var t = tracker()
        var out = flat(t.resumed(at: 2))
        out += flat(t.played(to: 4))
        out += flat(t.paused(at: 4))
        out += flat(t.resumed(at: 4))
        XCTAssertEqual(out, [Self.e(.start, 0, 2000), Self.e(.stop, 0, 4000), Self.e(.start, 0, 4000)])
    }

    func testSeekWithinAChapterGivesNothing() {
        var t = tracker()
        _ = t.resumed(at: 0)
        _ = t.played(to: 3)
        XCTAssertEqual(flat(t.seeked(to: 8)), [])
        XCTAssertEqual(flat(t.seeked(to: 1)), [])
        // A later pause stops where the playhead is.
        XCTAssertEqual(flat(t.paused(at: 2)), [Self.e(.stop, 0, 2000)])
    }

    func testSeekOutOfAChapterSkipsAtTheOriginThenStartsTheLanding() {
        var t = tracker()
        _ = t.resumed(at: 0)
        _ = t.played(to: 4)
        XCTAssertEqual(flat(t.seeked(to: 25)), [Self.e(.skip, 0, 4000), Self.e(.start, 2, 25000)])
        // Then back to an earlier chapter, as a chapter jump would.
        _ = t.played(to: 26)
        XCTAssertEqual(flat(t.seeked(to: 10)), [Self.e(.skip, 2, 26000), Self.e(.start, 1, 10000)])
    }

    func testSeekWhilePausedSkipsOnlyWhenAStartIsOpen() {
        var t = tracker()
        _ = t.resumed(at: 0)
        _ = t.played(to: 4)
        _ = t.paused(at: 4)
        // Paused: the pause closed the start, so nothing is open.
        XCTAssertEqual(flat(t.seeked(to: 15)), [])
        // Resuming starts the chapter it landed in, once.
        XCTAssertEqual(flat(t.resumed(at: 15)), [Self.e(.start, 1, 15000)])
    }

    func testEndedCompletesTheLastChapter() {
        var t = tracker()
        _ = t.resumed(at: 25)
        XCTAssertEqual(flat(t.ended()), [Self.e(.complete, 2, 30000)])
        XCTAssertEqual(flat(t.ended()), [])
        XCTAssertEqual(flat(t.closed(at: 30)), [])
    }

    func testClosedStopsOnlyWhenAChapterIsOpen() {
        var open = tracker()
        _ = open.resumed(at: 12)
        XCTAssertEqual(flat(open.closed(at: 13)), [Self.e(.stop, 1, 13000)])

        var paused = tracker()
        _ = paused.resumed(at: 12)
        _ = paused.paused(at: 13)
        XCTAssertEqual(flat(paused.closed(at: 13)), [])

        var never = tracker()
        XCTAssertEqual(flat(never.closed(at: 0)), [])
    }

    func testNeverTwoStartsWithoutAClosingEvent() {
        var t = tracker()
        var all: [ListenEvent] = []
        all += t.resumed(at: 0)
        all += t.resumed(at: 0)
        all += t.played(to: 5)
        all += t.seeked(to: 12)
        all += t.resumed(at: 12)
        all += t.played(to: 21)
        all += t.paused(at: 21)
        all += t.paused(at: 21)
        all += t.resumed(at: 21)
        all += t.resumed(at: 21)
        all += t.closed(at: 22)
        var openChapter: Int?
        for event in all {
            switch event.kind {
            case .start:
                XCTAssertNil(openChapter, "second start before a close: \(flat(all))")
                openChapter = event.chapter
            default:
                XCTAssertEqual(openChapter, event.chapter)
                openChapter = nil
            }
        }
        XCTAssertNil(openChapter)
    }

    func testEveryEventHasTheInjectedIDAndTime() {
        let ids = IDs(), clock = Clock()
        var t = tracker(ids: ids, clock: clock)
        var out = t.resumed(at: 0)
        out += t.played(to: 11)
        out += t.paused(at: 11)
        XCTAssertEqual(out.map(\.id), ids.made)
        XCTAssertEqual(out.count, 4)
        XCTAssertEqual(out.map(\.occurredAt), (1...4).map { Date(timeIntervalSince1970: 1_800_000_000 + Double($0)) })
        XCTAssertTrue(out.allSatisfy { $0.episodeID == 7 })
    }

    func testAGapBelongsToTheChapterBeforeAndTheEndToTheLast() {
        let t = ListenTracker(chapters: [(0, 10), (12, 20)], episodeID: 1, now: { Date() }, makeID: { UUID() })
        XCTAssertEqual(t.chapter(at: 11), 0)
        XCTAssertEqual(t.chapter(at: 12), 1)
        XCTAssertEqual(t.chapter(at: 99), 1)
    }
}
