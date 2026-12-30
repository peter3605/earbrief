// The fake server behind the sample screens: it answers from SampleData and keeps nothing.
#if DEBUG
import Foundation

struct SampleAPI: EarbriefAPI {
    let data: SampleData
    let unauthenticated = UnauthenticatedHook()

    func requestSigninLink(email: String) async throws {}
    func signIn(linkToken: String) async throws -> Date { .distantFuture }
    func signInWithApple(identityToken: String, nonce: String) async throws -> Date { .distantFuture }
    func signOut() async throws {}
    func me() async throws -> Me {
        Me(
            email: "sample@example.com", status: "active", appleLinked: true,
            listener: ListenerInfo(
                name: "Sample", started: true, timeZone: "America/New_York", delivery: data.delivery))
    }
    func linkApple(identityToken: String, nonce: String) async throws {}
    func deleteAccount() async throws {}

    func topics() async throws -> [Topic] {
        try reach()
        return [
            ("world", "World news", "World"), ("business", "Business", "Business"),
            ("tech", "Technology", "Tech"), ("science", "Science", "Science"), ("sports", "Sports", "Sports"),
        ].map { key, name, label in
            Topic(
                key: key, name: name, description: "Sample stories about \(name.lowercased()).",
                region: nil, regionName: nil,
                chosen: data.isMaking ? ["world", "tech", "science"].contains(key) : key != "sports",
                section: SectionTag(key: key, label: label))
        }
    }

    private func reach() throws {
        if data.isOffline { throw APIError.transport }
    }
    func setTopics(_ keys: [String]) async throws -> [String] { keys }

    func rules() async throws -> [RuleGroup] {
        [
            RuleGroup(
                id: 1, text: "More on harbours, less on celebrity news.", createdAt: "2026-12-01",
                fromSignup: true,
                rules: [
                    RuleItem(index: 0, text: "Prefer stories about harbours", active: true),
                    RuleItem(index: 1, text: "Skip celebrity news", active: true),
                ])
        ]
    }
    func addRule(text: String) async throws -> RuleAdded {
        RuleAdded(status: "added", preferenceID: 2, ruleCount: 1)
    }
    func setRule(preferenceID: Int, index: Int, active: Bool) async throws {}

    func episodes() async throws -> [Episode] { try await episodeList().episodes }
    func episodeList() async throws -> EpisodeList {
        try reach()
        return EpisodeList(episodes: data.episodes, missed: data.missed)
    }
    func episode(id: Int) async throws -> EpisodeDetail {
        try reach()
        guard let detail = data.details[id] else { throw APIError.notFound }
        return detail
    }
    func rate(episodeID: Int, segmentID: Int, rating: Int) async throws -> RatingReply {
        RatingReply(segmentID: segmentID, rating: rating)
    }
    func newFeedLink() async throws -> String { "https://example.com/feed.xml" }
    func sendListenEvents(_ events: [ListenEvent]) async throws -> ListenEventsReply {
        ListenEventsReply(accepted: events.count, duplicates: 0, rejected: 0)
    }

    func onboardingAbout(want: String, dontWant: String, opml: String?, timeZone: String?) async throws -> String? {
        nil
    }
    func firstEpisode() async throws -> FirstEpisodeState {
        data.isMaking
            ? FirstEpisodeState(
                state: "running",
                message: "Usually ready in about five minutes. It will appear here, so you can close the app.")
            : FirstEpisodeState(state: "ready", message: "Your first episode is ready.")
    }
}
#endif
