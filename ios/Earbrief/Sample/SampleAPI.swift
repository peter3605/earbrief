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
            listener: ListenerInfo(name: "Sample", started: true, timeZone: "America/New_York"))
    }
    func linkApple(identityToken: String, nonce: String) async throws {}
    func deleteAccount() async throws {}

    func topics() async throws -> [Topic] {
        ["World", "Business", "Tech", "Science", "Sports"].map {
            Topic(
                key: $0.lowercased(), name: $0, description: "Sample stories about \($0.lowercased()).",
                region: nil, regionName: nil, chosen: $0 != "Sports")
        }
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

    func episodes() async throws -> [Episode] { data.episodes }
    func episode(id: Int) async throws -> EpisodeDetail {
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
        FirstEpisodeState(state: "ready", message: "Your first episode is ready.")
    }
}
#endif
