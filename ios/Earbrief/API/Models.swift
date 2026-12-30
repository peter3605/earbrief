// Codable replies and bodies, matching docs/api/openapi.json. Keys are mapped explicitly. Dates
// such as "2026-12-05" stay strings; only `expires_at` is a Date.
import Foundation

struct Me: Codable, Equatable, Sendable {
    let email: String
    let status: String
    let appleLinked: Bool
    let listener: ListenerInfo?

    enum CodingKeys: String, CodingKey {
        case email, status, listener
        case appleLinked = "apple_linked"
    }
}

struct ListenerInfo: Codable, Equatable, Sendable {
    let name: String
    let started: Bool
    let timeZone: String
    /// The server's sentence about when the next episode arrives (EAR-B50 shows it as sent).
    var delivery: String? = nil

    enum CodingKeys: String, CodingKey {
        case name, started, delivery
        case timeZone = "time_zone"
    }
}

struct Topic: Codable, Equatable, Sendable {
    let key: String
    let name: String
    let description: String
    let region: String?
    let regionName: String?
    let chosen: Bool
    /// Nil for a null or missing `section`.
    var section: SectionTag? = nil

    enum CodingKeys: String, CodingKey {
        case key, name, description, region, chosen, section
        case regionName = "region_name"
    }
}

struct RuleItem: Codable, Equatable, Sendable {
    let index: Int
    let text: String
    let active: Bool
}

struct RuleGroup: Codable, Equatable, Sendable {
    let id: Int
    let text: String
    let createdAt: String
    let fromSignup: Bool
    let rules: [RuleItem]

    enum CodingKeys: String, CodingKey {
        case id, text, rules
        case createdAt = "created_at"
        case fromSignup = "from_signup"
    }
}

struct RuleAdded: Codable, Equatable, Sendable {
    let status: String
    let preferenceID: Int
    let ruleCount: Int

    enum CodingKeys: String, CodingKey {
        case status
        case preferenceID = "preference_id"
        case ruleCount = "rule_count"
    }
}

struct Episode: Codable, Equatable, Hashable, Sendable {
    let id: Int
    let date: String
    let title: String
    let durationSeconds: Int?
    /// Each story's section and length, in order. Nil for a null or missing `stories`.
    var stories: [EpisodeStory]? = nil

    enum CodingKeys: String, CodingKey {
        case id, date, title, stories
        case durationSeconds = "duration_s"
    }
}

struct EpisodeStory: Codable, Equatable, Hashable, Sendable {
    let section: SectionTag?
    let durationSeconds: Double

    enum CodingKeys: String, CodingKey {
        case section
        case durationSeconds = "duration_s"
    }
}

struct EpisodeList: Codable, Equatable, Sendable {
    let episodes: [Episode]
    /// The listener's date whose episode was due and not made, "YYYY-MM-DD". Nil for null or missing.
    var missed: String? = nil
}

struct SegmentSource: Codable, Equatable, Sendable {
    let title: String
    let url: String
}

struct WhyOutlet: Codable, Equatable, Sendable {
    let name: String
    let url: String?
}

/// Why a story was picked and who reported it (docs/specs/segment-why.md).
struct SegmentWhy: Codable, Equatable, Sendable {
    let outlets: [WhyOutlet]
    let independentSources: Int
    let exploration: Bool
    let reasons: [String]
    let recorded: Bool

    enum CodingKeys: String, CodingKey {
        case outlets, exploration, reasons, recorded
        case independentSources = "independent_sources"
    }
}

/// A story's section, as the API names it (`Theme.sectionRole` picks its colour).
struct SectionTag: Codable, Equatable, Hashable, Sendable {
    let key: String
    let label: String
}

struct Segment: Codable, Equatable, Sendable {
    let segmentID: Int?
    let title: String
    let start: Double
    let end: Double
    let rating: Int?
    let source: SegmentSource?
    /// Nil for a null or missing `why`, so older or cached replies still decode.
    let why: SegmentWhy?
    /// Nil for a null or missing `section`.
    let section: SectionTag?

    enum CodingKeys: String, CodingKey {
        case title, rating, source, why, section
        case segmentID = "segment_id"
        case start = "start_s"
        case end = "end_s"
    }

    init(segmentID: Int?, title: String, start: Double, end: Double, rating: Int?,
         source: SegmentSource?, why: SegmentWhy? = nil, section: SectionTag? = nil) {
        self.segmentID = segmentID
        self.title = title
        self.start = start
        self.end = end
        self.rating = rating
        self.source = source
        self.why = why
        self.section = section
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        segmentID = try c.decodeIfPresent(Int.self, forKey: .segmentID)
        title = try c.decode(String.self, forKey: .title)
        start = try c.decode(Double.self, forKey: .start)
        end = try c.decode(Double.self, forKey: .end)
        rating = try c.decodeIfPresent(Int.self, forKey: .rating)
        source = try c.decodeIfPresent(SegmentSource.self, forKey: .source)
        why = try c.decodeIfPresent(SegmentWhy.self, forKey: .why)
        section = try c.decodeIfPresent(SectionTag.self, forKey: .section)
    }
}

/// Lets a segment drive `.sheet(item:)`. Segments have no stable id of their own (the open and
/// close have a nil `segment_id`), and only story segments reach the sheet.
extension Segment: Identifiable {
    var id: String { "\(segmentID.map(String.init) ?? "-")|\(start)|\(title)" }
}

struct EpisodeDetail: Codable, Equatable, Sendable {
    let id: Int
    let date: String
    let title: String
    let durationSeconds: Int?
    let audioURL: String
    let chaptersURL: String
    let segments: [Segment]

    enum CodingKeys: String, CodingKey {
        case id, date, title, segments
        case durationSeconds = "duration_s"
        case audioURL = "audio_url"
        case chaptersURL = "chapters_url"
    }
}

struct RatingReply: Codable, Equatable, Sendable {
    let segmentID: Int
    let rating: Int

    enum CodingKeys: String, CodingKey {
        case rating
        case segmentID = "segment_id"
    }
}

struct FirstEpisodeState: Codable, Equatable, Sendable {
    let state: String
    let message: String
}

// MARK: request bodies and small replies (internal to the client)

struct ErrorBody: Decodable {
    let error: String
}

struct SessionReply: Decodable {
    let token: String
    let expiresAt: Date

    enum CodingKeys: String, CodingKey {
        case token
        case expiresAt = "expires_at"
    }
}

struct EmailBody: Encodable { let email: String }

struct LinkTokenBody: Encodable {
    let linkToken: String
    enum CodingKeys: String, CodingKey { case linkToken = "link_token" }
}

struct AppleBody: Encodable {
    let identityToken: String
    let nonce: String
    enum CodingKeys: String, CodingKey {
        case identityToken = "identity_token"
        case nonce
    }
}

struct KeysBody: Codable { let keys: [String] }
struct TopicsReply: Decodable { let topics: [Topic] }
struct RulesReply: Decodable { let groups: [RuleGroup] }
struct RuleBody: Encodable { let text: String }
struct ActiveBody: Encodable { let active: Bool }
struct RatingBody: Encodable { let rating: Int }
struct FeedLinkReply: Decodable {
    let feedURL: String
    enum CodingKeys: String, CodingKey { case feedURL = "feed_url" }
}

struct AboutBody: Encodable {
    let want: String
    let dontWant: String
    let opml: String?
    let timeZone: String?

    enum CodingKeys: String, CodingKey {
        case want, opml
        case dontWant = "dont_want"
        case timeZone = "time_zone"
    }
}

struct AboutReply: Decodable {
    let feedURL: String?
    enum CodingKeys: String, CodingKey { case feedURL = "feed_url" }
}

struct TimeZoneBody: Encodable {
    let timeZone: String
    enum CodingKeys: String, CodingKey { case timeZone = "time_zone" }
}

struct TimeZoneReply: Codable, Equatable, Sendable {
    let timeZone: String
    let delivery: String?

    enum CodingKeys: String, CodingKey {
        case delivery
        case timeZone = "time_zone"
    }
}

struct ShowsBody: Encodable { let opml: String }
struct ShowsReply: Decodable { let added: Int }

// MARK: listening events (docs/specs/listen-events.md, decision 0018)

enum ListenKind: String, Codable, Equatable, Sendable {
    case start, complete, skip, stop
}

/// One thing the player did in one chapter. `id` is made by the app and is how the server
/// de-duplicates a retried batch; it is sent lowercase.
struct ListenEvent: Codable, Equatable, Sendable {
    let id: UUID
    let episodeID: Int
    let chapter: Int
    let kind: ListenKind
    let positionMs: Int
    let occurredAt: Date

    enum CodingKeys: String, CodingKey {
        case id, chapter, kind
        case episodeID = "episode_id"
        case positionMs = "position_ms"
        case occurredAt = "occurred_at"
    }

    init(id: UUID, episodeID: Int, chapter: Int, kind: ListenKind, positionMs: Int, occurredAt: Date) {
        self.id = id
        self.episodeID = episodeID
        self.chapter = chapter
        self.kind = kind
        self.positionMs = positionMs
        self.occurredAt = occurredAt
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        guard let id = UUID(uuidString: try c.decode(String.self, forKey: .id)) else {
            throw DecodingError.dataCorruptedError(forKey: .id, in: c, debugDescription: "bad id")
        }
        self.id = id
        episodeID = try c.decode(Int.self, forKey: .episodeID)
        chapter = try c.decode(Int.self, forKey: .chapter)
        kind = try c.decode(ListenKind.self, forKey: .kind)
        positionMs = try c.decode(Int.self, forKey: .positionMs)
        guard let at = APIClient.parseDate(try c.decode(String.self, forKey: .occurredAt)) else {
            throw DecodingError.dataCorruptedError(forKey: .occurredAt, in: c, debugDescription: "bad date")
        }
        occurredAt = at
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(id.uuidString.lowercased(), forKey: .id)
        try c.encode(episodeID, forKey: .episodeID)
        try c.encode(chapter, forKey: .chapter)
        try c.encode(kind, forKey: .kind)
        try c.encode(positionMs, forKey: .positionMs)
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        try c.encode(formatter.string(from: occurredAt), forKey: .occurredAt)
    }
}

struct ListenEventsBody: Encodable { let events: [ListenEvent] }

struct ListenEventsReply: Codable, Equatable, Sendable {
    let accepted: Int
    let duplicates: Int
    let rejected: Int
}
