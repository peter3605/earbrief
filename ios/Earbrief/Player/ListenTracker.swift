// Turns what the player does into listening events (decision 0018, docs/specs/listen-events.md).
// Pure: no clock, no randomness and no AVFoundation of its own; the clock and the UUID maker are
// injected so a test can compare the exact events. Nothing here logs (EI-8).
import Foundation

struct ListenTracker: Sendable {
    typealias Chapter = (start: Double, end: Double)

    private let chapters: [Chapter]
    private let episodeID: Int
    private let now: @Sendable () -> Date
    private let makeID: @Sendable () -> UUID

    /// The chapter a `start` is open for: set by `start`, cleared by `complete`, `skip`, `stop`.
    private var open: Int?
    /// Whether playback is running (between `resumed` and `paused`, `ended` or `closed`).
    private var playing = false
    /// The last playhead heard, which is where a seek began.
    private var last: Double = 0

    init(
        chapters: [Chapter], episodeID: Int, now: @escaping @Sendable () -> Date,
        makeID: @escaping @Sendable () -> UUID
    ) {
        self.chapters = chapters
        self.episodeID = episodeID
        self.now = now
        self.makeID = makeID
    }

    /// The chapter holding a playhead: the last one that has begun (so a gap belongs to the
    /// chapter before it, and a playhead past the end to the last chapter). Used for display.
    func chapter(at position: Double) -> Int {
        chapters.lastIndex(where: { $0.start <= position }) ?? 0
    }

    /// The chapter an event for a playhead belongs to: as `chapter(at:)`, except that a playhead at
    /// or after a chapter's end, in the silence before the next one, belongs to the next chapter
    /// (docs/specs/listen-events.md, gaps).
    private func owner(at position: Double) -> Int {
        let begun = chapter(at: position)
        if begun < chapters.count - 1, position >= chapters[begun].end { return begun + 1 }
        return begun
    }

    /// The chapter a `start` is open for, if any.
    var openChapter: Int? { open }

    /// Playback began, or resumed after a pause, at `position`.
    mutating func resumed(at position: Double) -> [ListenEvent] {
        guard !chapters.isEmpty else { return [] }
        playing = true
        last = position
        guard open == nil else { return [] }
        return [begin(owner(at: position), position)]
    }

    /// A periodic time update during continuous playback. Crossing the end of a chapter
    /// completes it and starts the next.
    mutating func played(to position: Double) -> [ListenEvent] {
        defer { last = position }
        guard playing, let current = open, current < chapters.count - 1,
              position >= chapters[current].end
        else { return [] }
        let landed = owner(at: position)
        guard landed > current else {
            return [emit(.complete, current, position), begin(landed, position)]
        }
        // Every chapter end crossed: the first complete and the last start carry the update's
        // position, chapters wholly crossed in between start and complete at their own bounds.
        var events: [ListenEvent] = []
        for c in current..<landed {
            events.append(emit(.complete, c, c == current ? position : chapters[c].end))
            events.append(begin(c + 1, c + 1 == landed ? position : chapters[c + 1].start))
        }
        return events
    }

    /// A seek, a skip of 15 or 30 s, or a chapter jump.
    mutating func seeked(to position: Double) -> [ListenEvent] {
        let origin = last
        defer { last = position }
        guard let current = open else { return [] }
        let landed = owner(at: position)
        guard landed != current else { return [] }
        var events = [emit(.skip, current, origin)]
        open = nil
        if playing { events.append(begin(landed, position)) }
        return events
    }

    mutating func paused(at position: Double) -> [ListenEvent] {
        playing = false
        last = position
        guard let current = open else { return [] }
        return [emit(.stop, current, position)]
    }

    /// The item played to its end.
    mutating func ended() -> [ListenEvent] {
        playing = false
        guard open != nil, let finalChapter = chapters.indices.last else { return [] }
        last = chapters[finalChapter].end
        return [emit(.complete, finalChapter, last)]
    }

    /// The player screen was left with playback stopped, or a new episode replaced this one.
    mutating func closed(at position: Double) -> [ListenEvent] {
        playing = false
        last = position
        guard let current = open else { return [] }
        return [emit(.stop, current, position)]
    }

    // MARK: events

    private mutating func begin(_ chapter: Int, _ position: Double) -> ListenEvent {
        open = chapter
        return event(.start, chapter, position)
    }

    /// An event that closes the open start.
    private mutating func emit(_ kind: ListenKind, _ chapter: Int, _ position: Double) -> ListenEvent {
        open = nil
        return event(kind, chapter, position)
    }

    private func event(_ kind: ListenKind, _ chapter: Int, _ position: Double) -> ListenEvent {
        ListenEvent(
            id: makeID(), episodeID: episodeID, chapter: chapter, kind: kind,
            positionMs: max(0, Int((position * 1000).rounded())), occurredAt: now())
    }
}
