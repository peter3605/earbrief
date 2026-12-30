// What each sample scenario holds. Every headline and name is invented; links are example.com.
#if DEBUG
import Foundation

struct SampleData {
    /// The date the sample screens are drawn on, a Tuesday; nothing shown depends on the real date.
    static let today = "2026-12-29"
    static let now = Date(timeIntervalSince1970: 1_798_552_800)  // 2026-12-29 14:00 UTC

    private(set) var episodes: [Episode] = []
    private(set) var details: [Int: EpisodeDetail] = [:]
    /// The episodes with an audio file on the sample phone.
    private(set) var onPhone: [Int] = []
    private(set) var missed: String?
    private(set) var delivery: String?
    /// The server cannot be reached and the phone has no network.
    private(set) var isOffline = false
    private(set) var isMaking = false
    /// Saving the topics is refused, to show what a failed save looks like.
    private(set) var failsTopicSave = false
    private(set) var isAppleLinked = false

    init(scenario: SampleScenario) {
        switch scenario {
        case .empty:
            break
        case .making:
            isMaking = true
        case .ready:
            add(from: 0, sections: true)
            onPhone = [4, 3]
            delivery = Self.deliverySentence
        case .linked:
            add(from: 0, sections: true)
            onPhone = [4, 3]
            delivery = Self.deliverySentence
            isAppleLinked = true
        case .unsaved:
            add(from: 0, sections: true)
            onPhone = [4, 3]
            failsTopicSave = true
        case .weather:
            add(from: 0, sections: true, weather: true)
            onPhone = [4, 3]
        case .noSections:
            add(from: 0, sections: false)
            onPhone = [4]
        case .offline:
            add(from: 0, sections: true)
            isOffline = true
            onPhone = [4, 3]
        case .offlineEmpty:
            add(from: 0, sections: true)
            isOffline = true
        case .missed:
            add(from: 1, sections: true)
            markMissed()
            onPhone = [4]
        case .missedEmpty:
            add(from: 1, sections: true)
            markMissed()
        }
    }

    private static let deliverySentence = "We start making your episode at 5am New York time every day."

    private mutating func markMissed() {
        missed = Self.today
        delivery = Self.deliverySentence
    }

    /// The episodes, newest first, leaving out the first `skipped`.
    private mutating func add(from skipped: Int, sections: Bool, weather: Bool = false) {
        let made = [
            (5, Self.today, "Harbour towns vote on a shared tide gate"),
            (4, "2026-12-28", "A quieter week for freight"),
            (3, "2026-12-27", "Night trains return to the coast line"),
            (
                2, "2026-12-26",
                "Why the valley's three libraries are lending seed, soil tests and a very long ladder this winter"
            ),
            (1, "2026-12-25", "The bell foundry takes an apprentice"),
        ].dropFirst(skipped).map { Self.detail(id: $0.0, date: $0.1, title: $0.2, sections: sections, weather: weather) }
        details = Dictionary(uniqueKeysWithValues: made.map { ($0.id, $0) })
        episodes = made.map { detail in
            Episode(
                id: detail.id, date: detail.date, title: detail.title,
                durationSeconds: detail.durationSeconds,
                stories: sections
                    ? StoryBlock.from(detail).map {
                        EpisodeStory(section: $0.section, durationSeconds: $0.seconds)
                    } : nil)
        }
    }

    /// Title, seconds and section key and label; a nil key is a story with no section.
    private static let stories: [(title: String, seconds: Double, section: (String, String)?)] = [
        ("Harbour towns vote on a shared tide gate", 60, ("world", "World")),
        ("Bakeries pool their flour orders", 74, ("business", "Business")),
        ("A radio chip that runs on lamp light", 60, ("tech", "Tech")),
        ("Old glacier cores find a new freezer", 65, ("science", "Science")),
        ("The rowing league adds a night race", 56, ("sports", "Sports")),
        ("Lantern walk returns to the old quarter", 54, nil),
    ]

    /// Story 1 has two outlets and story 2 one with no link; every other has one outlet.
    private static func outlets(story number: Int) -> [WhyOutlet] {
        let courier = WhyOutlet(name: "Example Courier", url: "https://example.com/story")
        switch number {
        case 1: return [courier, WhyOutlet(name: "The Sample Ledger", url: "https://example.com/ledger")]
        case 2: return [WhyOutlet(name: "Example Radio Notes", url: nil)]
        default: return [courier]
        }
    }

    private static func detail(
        id: Int, date: String, title: String, sections: Bool, weather: Bool
    ) -> EpisodeDetail {
        var segments = [
            Segment(segmentID: nil, title: "Good morning", start: 0, end: 10, rating: nil, source: nil)
        ]
        var start = 10.0
        for (number, story) in stories.enumerated() {
            segments.append(
                Segment(
                    segmentID: id * 100 + number, title: story.title, start: start,
                    end: start + story.seconds, rating: nil,
                    source: SegmentSource(title: "Example Courier", url: "https://example.com/story"),
                    why: SegmentWhy(
                        outlets: outlets(story: number), independentSources: outlets(story: number).count,
                        exploration: false,
                        reasons: ["It matches the topics you follow.", "It's one of the bigger stories of the day."],
                        recorded: true),
                    section: sections ? story.section.map { SectionTag(key: $0.0, label: $0.1) } : nil))
            start += story.seconds
            // Traffic and weather sits after the second story: a chapter with no segment.
            if weather && number == 1 {
                segments.append(
                    Segment(
                        segmentID: nil, title: "Traffic and weather", start: start, end: start + 40,
                        rating: nil, source: nil))
                start += 40
            }
        }
        segments.append(
            Segment(segmentID: nil, title: "That's all", start: start, end: start + 10, rating: nil, source: nil))
        let duration = Int(start) + 10
        return EpisodeDetail(
            id: id, date: date, title: title, durationSeconds: duration,
            // The silent player reads the length from the query; nothing fetches this.
            audioURL: "https://example.com/episode-\(id).mp3?seconds=\(duration)",
            chaptersURL: "https://example.com/episode-\(id).json", segments: segments)
    }
}
#endif
