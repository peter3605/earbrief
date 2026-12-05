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

    enum CodingKeys: String, CodingKey {
        case name, started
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

    enum CodingKeys: String, CodingKey {
        case key, name, description, region, chosen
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

struct Episode: Codable, Equatable, Sendable {
    let id: Int
    let date: String
    let title: String
    let durationSeconds: Int?

    enum CodingKeys: String, CodingKey {
        case id, date, title
        case durationSeconds = "duration_s"
    }
}

struct SegmentSource: Codable, Equatable, Sendable {
    let title: String
    let url: String
}

struct Segment: Codable, Equatable, Sendable {
    let segmentID: Int?
    let title: String
    let start: Double
    let end: Double
    let rating: Int?
    let source: SegmentSource?

    enum CodingKeys: String, CodingKey {
        case title, rating, source
        case segmentID = "segment_id"
        case start = "start_s"
        case end = "end_s"
    }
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
struct EpisodesReply: Decodable { let episodes: [Episode] }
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
