// The rules of Now playing (EAR-B51, docs/specs/ios-app.md, "Now playing, and sources and why"), as
// pure functions: which chapters are listed and which is shown, and the scrubber's blocks.
import Foundation

enum PlayingScreen {
    /// The chapters' indexes less the greeting (first, with no segment) and the sign-off (last,
    /// with none).
    static func listed(_ segments: [Segment]) -> [Int] {
        var indexes = Array(segments.indices)
        if segments.count > 1, segments.last?.segmentID == nil { indexes.removeLast() }
        if segments.first?.segmentID == nil, !indexes.isEmpty { indexes.removeFirst() }
        return indexes
    }

    /// The listed chapter playing; before the first one the first, after the last one the last.
    static func shown(current: Int, listed: [Int]) -> Int? {
        listed.last { $0 <= current } ?? listed.first
    }

    /// "Next story" has nowhere to go from the last listed chapter.
    static func hasNext(current: Int, listed: [Int]) -> Bool {
        listed.last.map { current < $0 } ?? false
    }

    static func savedAnnouncement(_ title: String) -> String { "Saved for \(title)." }

    /// Rates the chapter that was shown at the press, and says so only when the server took it.
    @MainActor
    static func rate(
        _ model: PlayerModel, chapter: Int, value: Int, announce: (String) -> Void
    ) async {
        guard model.segments.indices.contains(chapter) else { return }
        let title = model.segments[chapter].title
        if await model.rate(chapter: chapter, value: value) { announce(savedAnnouncement(title)) }
    }

    /// Tapping a block plays from that chapter's start.
    @MainActor
    static func play(_ model: PlayerModel, chapter: Int) {
        model.jump(toChapter: chapter)
        model.play()
    }

    static func savingLine(_ fraction: Double) -> String {
        "Saving, \(Int((min(max(fraction, 0), 1) * 100).rounded()))%"
    }
}

/// The scrubber at one width: a block per listed chapter, or one neutral block with none.
struct ScrubberLayout: Equatable {
    static let gap = 3.0
    static let minimumBlock = 24.0

    /// The stretch of the episode each block stands for: together, all of it.
    let spans: [ClosedRange<Double>]
    let widths: [Double]

    init(segments: [Segment], listed: [Int], duration: Double, width: Double) {
        let end = max(duration, 0)
        guard !listed.isEmpty else {
            spans = [0...end]
            widths = [max(width, 0)]
            return
        }
        spans = listed.indices.map { block in
            let lower = block == 0 ? 0 : min(segments[listed[block]].start, end)
            let upper = block == listed.count - 1 ? end : min(segments[listed[block + 1]].start, end)
            return lower...max(lower, upper)
        }
        widths = Self.widths(
            lengths: listed.map { max(segments[$0].end - segments[$0].start, 0) }, total: width)
    }

    /// Widths by length that fill `total` with the gaps, none under the minimum when they all fit.
    static func widths(lengths: [Double], total: Double) -> [Double] {
        guard !lengths.isEmpty else { return [] }
        let space = max(total - gap * Double(lengths.count - 1), 0)
        let minimums = Array(repeating: minimumBlock, count: lengths.count)
        if minimumBlock * Double(lengths.count) <= space {
            return StoryBlock.heights(weights: lengths, minimums: minimums, total: space)
        }
        let sum = lengths.reduce(0, +)
        return lengths.map { sum > 0 ? space * $0 / sum : space / Double(lengths.count) }
    }

    private var end: Double { spans.last?.upperBound ?? 0 }

    private var width: Double { widths.reduce(0, +) + Self.gap * Double(max(widths.count - 1, 0)) }

    /// The place in the episode under `x`; a gap between blocks is the next one's start.
    func position(atX x: Double) -> Double {
        if x <= 0 { return 0 }
        if x >= width { return end }
        var left = 0.0
        for (span, block) in zip(spans, widths) {
            if x < left { return span.lowerBound }
            if x < left + block {
                return span.lowerBound + (x - left) / block * (span.upperBound - span.lowerBound)
            }
            left += block + Self.gap
        }
        return end
    }

    func x(of position: Double) -> Double {
        if position <= 0 { return 0 }
        if position >= end { return width }
        var left = 0.0
        for (span, block) in zip(spans, widths) {
            if position < span.upperBound {
                let length = span.upperBound - span.lowerBound
                return left + (position - span.lowerBound) / length * block
            }
            left += block + Self.gap
        }
        return width
    }
}

/// A finger dragged across the scrubber: the time follows it, and only letting go seeks.
struct ScrubDrag {
    private(set) var position: Double?

    mutating func move(toX x: Double, in layout: ScrubberLayout) {
        position = layout.position(atX: x)
    }

    mutating func release(atX x: Double, in layout: ScrubberLayout, seek: (Double) -> Void) {
        position = nil
        seek(layout.position(atX: x))
    }

    mutating func cancel() { position = nil }
}
