// The hand-written client for /api/v1 (decision 0017). View models depend on `EarbriefAPI`, not on
// this type. Nothing here prints or logs a token, an identity token, a link token or an email
// (EI-8).
import Foundation

/// One entry per route in docs/api/openapi.json. A test checks each against the schema, so a
/// renamed or removed server route fails the iOS tests.
enum Route: CaseIterable {
    case requestSigninLink, signIn, signInWithApple, signOut
    case me, linkApple, deleteAccount, newFeedLink
    case topics, setTopics
    case rules, addRule, setRule
    case episodes, episode, rate, listenEvents
    case onboardingAbout, firstEpisode
    case setTimeZone, importShows

    var method: String {
        switch self {
        case .requestSigninLink, .signIn, .signInWithApple, .linkApple, .newFeedLink, .addRule,
             .onboardingAbout, .listenEvents, .importShows:
            "POST"
        case .signOut, .deleteAccount: "DELETE"
        case .me, .topics, .rules, .episodes, .episode, .firstEpisode: "GET"
        case .setTopics, .rate, .setTimeZone: "PUT"
        case .setRule: "PATCH"
        }
    }

    /// The path as the schema writes it, with `{name}` placeholders.
    var template: String {
        switch self {
        case .requestSigninLink: "/api/v1/signin-link"
        case .signIn, .signOut: "/api/v1/session"
        case .signInWithApple: "/api/v1/session/apple"
        case .me, .deleteAccount: "/api/v1/me"
        case .linkApple: "/api/v1/me/apple"
        case .newFeedLink: "/api/v1/me/feed-link"
        case .topics, .setTopics: "/api/v1/topics"
        case .rules, .addRule: "/api/v1/rules"
        case .setRule: "/api/v1/rules/{preference_id}/{index}"
        case .episodes: "/api/v1/episodes"
        case .episode: "/api/v1/episodes/{episode_id}"
        case .rate: "/api/v1/episodes/{episode_id}/segments/{segment_id}/rating"
        case .listenEvents: "/api/v1/listen-events"
        case .onboardingAbout: "/api/v1/onboarding/about"
        case .firstEpisode: "/api/v1/onboarding/first-episode"
        case .setTimeZone: "/api/v1/me/time-zone"
        case .importShows: "/api/v1/me/shows"
        }
    }

    /// The routes that take no bearer: the sign-in routes and the link request.
    var needsBearer: Bool {
        switch self {
        case .requestSigninLink, .signIn, .signInWithApple: false
        default: true
        }
    }

    func path(_ params: [String: Int] = [:]) -> String {
        var path = template
        for (name, value) in params { path = path.replacingOccurrences(of: "{\(name)}", with: String(value)) }
        return path
    }
}

/// One place to hear that the server no longer knows the session (401 `unauthenticated`, EAR-B26d).
/// `APIClient` fires it after clearing the token store; `AuthModel` subscribes. The handler runs on
/// the main actor and `fire()` returns after it ran, so a caller that awaited the failed call can
/// rely on the state having changed.
final class UnauthenticatedHook: @unchecked Sendable {
    private let lock = NSLock()
    private var handler: (@MainActor @Sendable () -> Void)?

    func subscribe(_ handler: @escaping @MainActor @Sendable () -> Void) {
        lock.withLock { self.handler = handler }
    }

    func fire() async {
        guard let handler = lock.withLock({ self.handler }) else { return }
        await MainActor.run { handler() }
    }
}

protocol EarbriefAPI: Sendable {
    var unauthenticated: UnauthenticatedHook { get }
    func requestSigninLink(email: String) async throws
    @discardableResult func signIn(linkToken: String) async throws -> Date
    @discardableResult func signInWithApple(identityToken: String, nonce: String) async throws -> Date
    func signOut() async throws
    func me() async throws -> Me
    func linkApple(identityToken: String, nonce: String) async throws
    func deleteAccount() async throws

    func topics() async throws -> [Topic]
    func setTopics(_ keys: [String]) async throws -> [String]

    func rules() async throws -> [RuleGroup]
    func addRule(text: String) async throws -> RuleAdded
    func setRule(preferenceID: Int, index: Int, active: Bool) async throws

    func episodes() async throws -> [Episode]
    /// The episodes and the missed date, from the same route as `episodes()`.
    func episodeList() async throws -> EpisodeList
    func episode(id: Int) async throws -> EpisodeDetail
    func rate(episodeID: Int, segmentID: Int, rating: Int) async throws -> RatingReply
    func newFeedLink() async throws -> String
    func sendListenEvents(_ events: [ListenEvent]) async throws -> ListenEventsReply

    func onboardingAbout(want: String, dontWant: String, opml: String?, timeZone: String?) async throws -> String?
    func firstEpisode() async throws -> FirstEpisodeState

    func setTimeZone(_ identifier: String) async throws -> TimeZoneReply
    /// The number of shows added from an OPML file's text.
    func importShows(opml: String) async throws -> Int
}

extension EarbriefAPI {
    func episodeList() async throws -> EpisodeList { EpisodeList(episodes: try await episodes()) }
}

struct APIClient: EarbriefAPI {
    let baseURL: URL
    let session: URLSession
    let tokens: any TokenStore
    let unauthenticated = UnauthenticatedHook()

    init(baseURL: URL, tokens: any TokenStore, session: URLSession = .shared) {
        self.baseURL = baseURL
        self.tokens = tokens
        self.session = session
    }

    // MARK: sign-in

    func requestSigninLink(email: String) async throws {
        try await send(.requestSigninLink, body: EmailBody(email: email))
    }

    @discardableResult
    func signIn(linkToken: String) async throws -> Date {
        let reply: SessionReply = try await fetch(.signIn, body: LinkTokenBody(linkToken: linkToken))
        tokens.save(reply.token)
        return reply.expiresAt
    }

    @discardableResult
    func signInWithApple(identityToken: String, nonce: String) async throws -> Date {
        let reply: SessionReply = try await fetch(
            .signInWithApple, body: AppleBody(identityToken: identityToken, nonce: nonce))
        tokens.save(reply.token)
        return reply.expiresAt
    }

    /// Ends the session on the server, and always forgets the token here: the listener asked to
    /// sign out, whether or not the server could be reached.
    func signOut() async throws {
        defer { tokens.clear() }
        guard tokens.load() != nil else { return }
        try await send(.signOut)
    }

    func me() async throws -> Me { try await fetch(.me) }

    func linkApple(identityToken: String, nonce: String) async throws {
        try await send(.linkApple, body: AppleBody(identityToken: identityToken, nonce: nonce))
    }

    /// Clears the token on success, and on `notFound` (the account or session is already gone).
    /// Any other failure (admin, busy) keeps it so the listener can try again.
    func deleteAccount() async throws {
        do {
            try await send(.deleteAccount)
            tokens.clear()
        } catch APIError.notFound {
            tokens.clear()
            throw APIError.notFound
        }
    }

    // MARK: topics, rules

    func topics() async throws -> [Topic] {
        let reply: TopicsReply = try await fetch(.topics)
        return reply.topics
    }

    func setTopics(_ keys: [String]) async throws -> [String] {
        let reply: KeysBody = try await fetch(.setTopics, body: KeysBody(keys: keys))
        return reply.keys
    }

    func rules() async throws -> [RuleGroup] {
        let reply: RulesReply = try await fetch(.rules)
        return reply.groups
    }

    func addRule(text: String) async throws -> RuleAdded {
        try await fetch(.addRule, body: RuleBody(text: text))
    }

    func setRule(preferenceID: Int, index: Int, active: Bool) async throws {
        try await send(
            .setRule, params: ["preference_id": preferenceID, "index": index],
            body: ActiveBody(active: active))
    }

    // MARK: episodes

    func episodes() async throws -> [Episode] { try await episodeList().episodes }

    func episodeList() async throws -> EpisodeList { try await fetch(.episodes) }

    func episode(id: Int) async throws -> EpisodeDetail {
        try await fetch(.episode, params: ["episode_id": id])
    }

    func rate(episodeID: Int, segmentID: Int, rating: Int) async throws -> RatingReply {
        try await fetch(
            .rate, params: ["episode_id": episodeID, "segment_id": segmentID],
            body: RatingBody(rating: rating))
    }

    func sendListenEvents(_ events: [ListenEvent]) async throws -> ListenEventsReply {
        try await fetch(.listenEvents, body: ListenEventsBody(events: events))
    }

    func newFeedLink() async throws -> String {
        let reply: FeedLinkReply = try await fetch(.newFeedLink)
        return reply.feedURL
    }

    // MARK: onboarding

    func onboardingAbout(want: String, dontWant: String, opml: String?, timeZone: String?) async throws -> String? {
        let reply: AboutReply = try await fetch(
            .onboardingAbout,
            body: AboutBody(want: want, dontWant: dontWant, opml: opml, timeZone: timeZone))
        return reply.feedURL
    }

    func firstEpisode() async throws -> FirstEpisodeState { try await fetch(.firstEpisode) }

    // MARK: settings

    func setTimeZone(_ identifier: String) async throws -> TimeZoneReply {
        try await fetch(.setTimeZone, body: TimeZoneBody(timeZone: identifier))
    }

    func importShows(opml: String) async throws -> Int {
        let reply: ShowsReply = try await fetch(.importShows, body: ShowsBody(opml: opml))
        return reply.added
    }

    // MARK: transport

    private func fetch<Reply: Decodable>(
        _ route: Route, params: [String: Int] = [:], body: (any Encodable)? = nil
    ) async throws -> Reply {
        let data = try await perform(route, params: params, body: body)
        do {
            return try Self.decoder.decode(Reply.self, from: data)
        } catch {
            throw APIError.decoding
        }
    }

    private func send(_ route: Route, params: [String: Int] = [:], body: (any Encodable)? = nil) async throws {
        _ = try await perform(route, params: params, body: body)
    }

    private func perform(_ route: Route, params: [String: Int], body: (any Encodable)?) async throws -> Data {
        var token: String?
        if route.needsBearer {
            switch tokens.lookup() {
            case .token(let held): token = held
            case .missing: throw APIError.notSignedIn
            case .locked: throw APIError.tokenUnreadable
            }
        }
        guard let url = URL(string: baseURL.absoluteString.trimmingSuffix("/") + route.path(params)) else {
            throw APIError.transport
        }
        var request = URLRequest(url: url)
        request.httpMethod = route.method
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            do { request.httpBody = try JSONEncoder().encode(AnyEncodable(body)) } catch { throw APIError.decoding }
        }

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch {
            throw APIError.transport
        }
        guard let http = response as? HTTPURLResponse else { throw APIError.transport }
        guard (200..<300).contains(http.statusCode) else {
            let code = (try? JSONDecoder().decode(ErrorBody.self, from: data))?.error
            let error = APIError.from(status: http.statusCode, code: code)
            // A bearer the server no longer accepts: forget it and tell the app, whatever the call
            // was. `invalid_token` and `invalid_link` mean the submitted token failed, not the session.
            // A late refusal of an earlier login's bearer must not end the one held now.
            let held = tokens.load()
            if route.needsBearer, error == .unauthorized("unauthenticated"), held == nil || held == token {
                tokens.clear()
                await unauthenticated.fire()
            }
            throw error
        }
        return data
    }

    static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .custom { decoder in
            let text = try decoder.singleValueContainer().decode(String.self)
            if let date = parseDate(text) { return date }
            throw DecodingError.dataCorrupted(
                .init(codingPath: decoder.codingPath, debugDescription: "bad date"))
        }
        return decoder
    }()

    /// ISO 8601, with or without fractional seconds, and with a zone (the server's are UTC); a
    /// zoneless value is read as UTC.
    static func parseDate(_ text: String) -> Date? {
        let withFraction = ISO8601DateFormatter()
        withFraction.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = withFraction.date(from: text) { return date }
        let plain = ISO8601DateFormatter()
        if let date = plain.date(from: text) { return date }
        return text.range(of: #"(Z|[+-]\d\d:\d\d)$"#, options: .regularExpression) == nil
            ? parseDate(text + "Z") : nil
    }
}

private extension String {
    func trimmingSuffix(_ suffix: String) -> String {
        hasSuffix(suffix) ? String(dropLast(suffix.count)) : self
    }
}

private struct AnyEncodable: Encodable {
    let value: any Encodable
    init(_ value: any Encodable) { self.value = value }
    func encode(to encoder: Encoder) throws { try value.encode(to: encoder) }
}
