// What each sample scenario holds. Every headline and name is invented; links are example.com.
#if DEBUG
import Foundation

struct SampleData {
    let episodes: [Episode]
    let details: [Int: EpisodeDetail]

    init(scenario: SampleScenario) {
        switch scenario {
        case .empty:
            episodes = []
            details = [:]
        case .ready:
            let made = [
                Self.detail(id: 3, date: "2026-12-28", title: "Harbour towns vote on a shared tide gate"),
                Self.detail(id: 2, date: "2026-12-27", title: "A quieter week for freight"),
                Self.detail(
                    id: 1, date: "2026-12-26",
                    title: "Why the valley's three libraries are lending seed, soil tests and a very long ladder this winter"),
            ]
            details = Dictionary(uniqueKeysWithValues: made.map { ($0.id, $0) })
            episodes = made.map {
                Episode(id: $0.id, date: $0.date, title: $0.title, durationSeconds: $0.durationSeconds)
            }
        }
    }

    /// Title and section key and label; a nil key is a story with no section.
    private static let stories: [(title: String, section: (String, String)?)] = [
        ("Harbour towns vote on a shared tide gate", ("world", "World")),
        ("Bakeries pool their flour orders", ("business", "Business")),
        ("A radio chip that runs on lamp light", ("tech", "Tech")),
        ("Old glacier cores find a new freezer", ("science", "Science")),
        ("The rowing league adds a night race", ("sports", "Sports")),
        ("Lantern walk returns to the old quarter", nil),
    ]

    private static func detail(id: Int, date: String, title: String) -> EpisodeDetail {
        let storySeconds = 90.0
        var segments = [
            Segment(segmentID: nil, title: "Good morning", start: 0, end: 20, rating: nil, source: nil)
        ]
        for (number, story) in stories.enumerated() {
            let start = 20 + Double(number) * storySeconds
            segments.append(
                Segment(
                    segmentID: id * 100 + number, title: story.title, start: start, end: start + storySeconds,
                    rating: nil,
                    source: SegmentSource(title: "Example Courier", url: "https://example.com/story"),
                    why: SegmentWhy(
                        outlets: [WhyOutlet(name: "Example Courier", url: "https://example.com/story")],
                        independentSources: 2, exploration: false, reasons: ["You follow this topic."],
                        recorded: true),
                    section: story.section.map { SectionTag(key: $0.0, label: $0.1) }))
        }
        let end = 20 + Double(stories.count) * storySeconds
        segments.append(
            Segment(segmentID: nil, title: "That's all", start: end, end: end + 20, rating: nil, source: nil))
        let duration = Int(end) + 20
        return EpisodeDetail(
            id: id, date: date, title: title, durationSeconds: duration,
            // The silent player reads the length from the query; nothing fetches this.
            audioURL: "https://example.com/episode-\(id).mp3?seconds=\(duration)",
            chaptersURL: "https://example.com/episode-\(id).json", segments: segments)
    }
}
#endif
