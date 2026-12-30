import XCTest
@testable import Earbrief

/// The client against a stub URLProtocol: methods, paths, bodies, the bearer header, the error
/// map, reply decoding and the token store's side effects.
final class APIClientTests: XCTestCase {
    let base = URL(string: "https://api.example.test")!

    func client(token: String? = "tok-123") -> (APIClient, MemoryTokenStore) {
        let store = MemoryTokenStore(token: token)
        return (APIClient(baseURL: base, tokens: store, session: StubProtocol.session()), store)
    }

    func lastSent() throws -> (method: String, path: String, json: [String: Any]?, auth: String?) {
        let sent = try XCTUnwrap(StubProtocol.sent.last)
        let json = sent.body.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        return (
            sent.request.httpMethod ?? "", sent.request.url?.path ?? "", json,
            sent.request.value(forHTTPHeaderField: "Authorization"))
    }

    // MARK: fixtures shaped like the schema

    static let meJSON = #"{"email":"a@example.com","status":"active","apple_linked":true,"listener":{"name":"A","started":true,"time_zone":"America/New_York"}}"#
    static let sessionJSON = #"{"token":"new-token","expires_at":"2027-01-04T12:00:00.123456+00:00"}"#
    static let topicJSON = #"{"key":"world","name":"World","description":"d","region":null,"region_name":null,"chosen":true}"#
    static let episodeJSON = #"{"id":7,"date":"2026-12-05","title":"Friday","duration_s":null}"#
    static let detailJSON = #"{"id":7,"date":"2026-12-05","title":"Friday","duration_s":600,"audio_url":"/media/a.mp3","chapters_url":"/media/c.json","segments":[{"segment_id":3,"title":"S","start_s":0,"end_s":61.5,"rating":-1,"source":{"title":"T","url":"https://x.test"}},{"segment_id":null,"title":"Intro","start_s":0,"end_s":5,"rating":null,"source":null}]}"#

    func testALateRefusalOfAnEarlierBearerKeepsTheOneHeldNow() async {
        let (api, store) = client(token: "old")
        StubProtocol.install { _ in
            store.save("new")
            return .init(status: 401, body: #"{"error":"unauthenticated"}"#)
        }
        _ = try? await api.me()
        XCTAssertEqual(store.load(), "new")
    }

    // MARK: every method: method, path, body, bearer

    func testEveryMethodSendsRightMethodPathAndBody() async throws {
        let replies: [String: String] = [
            "/api/v1/session": Self.sessionJSON,
            "/api/v1/session/apple": Self.sessionJSON,
            "/api/v1/me": Self.meJSON,
            "/api/v1/topics": #"{"topics":[\#(Self.topicJSON)],"keys":["world"]}"#,
            "/api/v1/rules": #"{"groups":[],"status":"saved","preference_id":4,"rule_count":2}"#,
            "/api/v1/episodes": #"{"episodes":[\#(Self.episodeJSON)]}"#,
            "/api/v1/episodes/7": Self.detailJSON,
            "/api/v1/episodes/7/segments/3/rating": #"{"segment_id":3,"rating":1}"#,
            "/api/v1/me/feed-link": #"{"feed_url":"https://f.test/feed/x"}"#,
            "/api/v1/onboarding/about": #"{"feed_url":null}"#,
            "/api/v1/onboarding/first-episode": #"{"state":"queued","message":"m"}"#,
        ]
        StubProtocol.install { request in
            .init(status: 200, body: replies[request.url!.path] ?? "{}")
        }
        let (api, _) = client()

        func check(_ method: String, _ path: String, _ body: [String: Any]?, bearer: Bool = true,
                   _ call: () async throws -> Void) async throws {
            try await call()
            let sent = try lastSent()
            XCTAssertEqual(sent.method, method, path)
            XCTAssertEqual(sent.path, path)
            if let body {
                XCTAssertEqual(sent.json as NSDictionary?, body as NSDictionary, path)
            } else {
                XCTAssertNil(sent.json, path)
            }
            XCTAssertEqual(sent.auth, bearer ? "Bearer tok-123" : nil, path)
        }

        try await check("POST", "/api/v1/signin-link", ["email": "a@example.com"], bearer: false) {
            try await api.requestSigninLink(email: "a@example.com")
        }
        try await check("POST", "/api/v1/session", ["link_token": "LT"], bearer: false) {
            try await api.signIn(linkToken: "LT")
        }
        try await check("POST", "/api/v1/session/apple", ["identity_token": "IT", "nonce": "N"], bearer: false) {
            try await api.signInWithApple(identityToken: "IT", nonce: "N")
        }
        // The two sign-in calls above saved "new-token"; the rest use whatever is held.
        let (authed, _) = client()
        try await check("GET", "/api/v1/me", nil) { _ = try await authed.me() }
        try await check("POST", "/api/v1/me/apple", ["identity_token": "IT", "nonce": "N"]) {
            try await authed.linkApple(identityToken: "IT", nonce: "N")
        }
        try await check("GET", "/api/v1/topics", nil) { _ = try await authed.topics() }
        try await check("PUT", "/api/v1/topics", ["keys": ["world"]]) {
            let keys = try await authed.setTopics(["world"])
            XCTAssertEqual(keys, ["world"])
        }
        try await check("GET", "/api/v1/rules", nil) { _ = try await authed.rules() }
        try await check("POST", "/api/v1/rules", ["text": "no sports"]) {
            let added = try await authed.addRule(text: "no sports")
            XCTAssertEqual(added, RuleAdded(status: "saved", preferenceID: 4, ruleCount: 2))
        }
        try await check("PATCH", "/api/v1/rules/4/1", ["active": false]) {
            try await authed.setRule(preferenceID: 4, index: 1, active: false)
        }
        try await check("GET", "/api/v1/episodes", nil) { _ = try await authed.episodes() }
        try await check("GET", "/api/v1/episodes/7", nil) { _ = try await authed.episode(id: 7) }
        try await check("PUT", "/api/v1/episodes/7/segments/3/rating", ["rating": 1]) {
            let reply = try await authed.rate(episodeID: 7, segmentID: 3, rating: 1)
            XCTAssertEqual(reply, RatingReply(segmentID: 3, rating: 1))
        }
        try await check("POST", "/api/v1/me/feed-link", nil) {
            let url = try await authed.newFeedLink()
            XCTAssertEqual(url, "https://f.test/feed/x")
        }
        try await check(
            "POST", "/api/v1/onboarding/about",
            ["want": "w", "dont_want": "d", "opml": "<opml/>", "time_zone": "Europe/London"]
        ) {
            let feed = try await authed.onboardingAbout(
                want: "w", dontWant: "d", opml: "<opml/>", timeZone: "Europe/London")
            XCTAssertNil(feed)
        }
        try await check("GET", "/api/v1/onboarding/first-episode", nil) {
            let state = try await authed.firstEpisode()
            XCTAssertEqual(state, FirstEpisodeState(state: "queued", message: "m"))
        }
        try await check("DELETE", "/api/v1/session", nil) { try await authed.signOut() }
        let (deleting, _) = client()
        try await check("DELETE", "/api/v1/me", nil) { try await deleting.deleteAccount() }
    }

    func testOptionalAboutFieldsAreOmitted() async throws {
        StubProtocol.install { _ in .init(status: 201, body: #"{"feed_url":"https://f.test/x"}"#) }
        let (api, _) = client()
        let feed = try await api.onboardingAbout(want: "", dontWant: "", opml: nil, timeZone: nil)
        XCTAssertEqual(feed, "https://f.test/x")
        let sent = try lastSent()
        XCTAssertEqual(sent.json as NSDictionary?, ["want": "", "dont_want": ""] as NSDictionary)
    }

    // MARK: bearer

    func testNoBearerOnSigninRoutes() async throws {
        StubProtocol.install { request in
            request.url!.path == "/api/v1/signin-link"
                ? .init(status: 202) : .init(status: 201, body: Self.sessionJSON)
        }
        let (api, _) = client(token: "held")
        try await api.requestSigninLink(email: "a@example.com")
        try await api.signIn(linkToken: "x")
        try await api.signInWithApple(identityToken: "i", nonce: "n")
        XCTAssertEqual(StubProtocol.sent.count, 3)
        for sent in StubProtocol.sent {
            XCTAssertNil(sent.request.value(forHTTPHeaderField: "Authorization"))
        }
    }

    func testAuthedCallWithNoTokenThrowsAndMakesNoRequest() async {
        StubProtocol.install { _ in .init(status: 200) }
        let (api, _) = client(token: nil)
        do {
            _ = try await api.me()
            XCTFail("expected notSignedIn")
        } catch {
            XCTAssertEqual(error as? APIError, .notSignedIn)
        }
        do {
            _ = try await api.episodes()
            XCTFail("expected notSignedIn")
        } catch {
            XCTAssertEqual(error as? APIError, .notSignedIn)
        }
        XCTAssertTrue(StubProtocol.sent.isEmpty)
    }

    // MARK: errors

    func testStatusMapping() async {
        let cases: [(Int, String, APIError)] = [
            (404, #"{"error":"not_found"}"#, .notFound),
            (401, #"{"error":"invalid_link"}"#, .unauthorized("invalid_link")),
            (401, "", .unauthorized(nil)),
            (403, #"{"error":"admin"}"#, .forbidden("admin")),
            (409, #"{"error":"busy"}"#, .conflict("busy")),
            (422, #"{"error":"no_topics"}"#, .invalid("no_topics")),
            (422, #"{"detail":[]}"#, .invalid(nil)),
            (429, #"{"error":"rate_limited"}"#, .rateLimited),
            (500, "oops", .server(500)),
            (503, "", .server(503)),
        ]
        for (status, body, expected) in cases {
            StubProtocol.install { _ in .init(status: status, body: body) }
            let (api, _) = client()
            do {
                _ = try await api.me()
                XCTFail("expected \(expected)")
            } catch {
                XCTAssertEqual(error as? APIError, expected, "\(status)")
            }
        }
    }

    func testTransportError() async {
        StubProtocol.install { _ in .init(status: 0, error: URLError(.notConnectedToInternet)) }
        let (api, _) = client()
        do {
            _ = try await api.me()
            XCTFail("expected transport")
        } catch {
            XCTAssertEqual(error as? APIError, .transport)
        }
    }

    func testBadReplyIsDecodingError() async {
        StubProtocol.install { _ in .init(status: 200, body: #"{"email":1}"#) }
        let (api, _) = client()
        do {
            _ = try await api.me()
            XCTFail("expected decoding")
        } catch {
            XCTAssertEqual(error as? APIError, .decoding)
        }
    }

    // MARK: decoding

    func testRepliesDecode() async throws {
        StubProtocol.install { request in
            switch request.url!.path {
            case "/api/v1/me": return .init(status: 200, body: Self.meJSON)
            case "/api/v1/topics":
                return .init(status: 200, body: #"{"topics":[\#(Self.topicJSON)]}"#)
            case "/api/v1/rules":
                return .init(status: 200, body: #"{"groups":[{"id":1,"text":"t","created_at":"2026-12-01T00:00:00+00:00","from_signup":true,"rules":[{"index":0,"text":"r","active":true}]}]}"#)
            case "/api/v1/episodes":
                return .init(status: 200, body: #"{"episodes":[\#(Self.episodeJSON)]}"#)
            default: return .init(status: 200, body: Self.detailJSON)
            }
        }
        let (api, _) = client()
        let me = try await api.me()
        XCTAssertEqual(me.email, "a@example.com")
        XCTAssertTrue(me.appleLinked)
        XCTAssertEqual(me.listener, ListenerInfo(name: "A", started: true, timeZone: "America/New_York"))
        let topics = try await api.topics()
        XCTAssertEqual(topics.first?.key, "world")
        XCTAssertNil(topics.first?.region)
        XCTAssertEqual(topics.first?.chosen, true)
        let groups = try await api.rules()
        XCTAssertEqual(groups.first?.rules.first, RuleItem(index: 0, text: "r", active: true))
        XCTAssertEqual(groups.first?.fromSignup, true)
        let episodes = try await api.episodes()
        XCTAssertEqual(episodes, [Episode(id: 7, date: "2026-12-05", title: "Friday", durationSeconds: nil)])
        let detail = try await api.episode(id: 7)
        XCTAssertEqual(detail.durationSeconds, 600)
        XCTAssertEqual(detail.audioURL, "/media/a.mp3")
        XCTAssertEqual(detail.segments.count, 2)
        XCTAssertEqual(detail.segments[0].segmentID, 3)
        XCTAssertEqual(detail.segments[0].end, 61.5)
        XCTAssertEqual(detail.segments[0].rating, -1)
        XCTAssertEqual(detail.segments[0].source, SegmentSource(title: "T", url: "https://x.test"))
        XCTAssertNil(detail.segments[1].segmentID)
        XCTAssertNil(detail.segments[1].source)
    }

    func testExpiresAtParsesWithAndWithoutFractionAndZone() {
        XCTAssertNotNil(APIClient.parseDate("2027-01-04T12:00:00.123456+00:00"))
        XCTAssertNotNil(APIClient.parseDate("2027-01-04T12:00:00Z"))
        XCTAssertNotNil(APIClient.parseDate("2027-01-04T12:00:00"))
        XCTAssertNil(APIClient.parseDate("tomorrow"))
    }

    // MARK: the token store

    func testSignInSavesTheToken() async throws {
        StubProtocol.install { _ in .init(status: 201, body: Self.sessionJSON) }
        let (api, store) = client(token: nil)
        let expires = try await api.signIn(linkToken: "LT")
        XCTAssertEqual(store.load(), "new-token")
        XCTAssertGreaterThan(expires.timeIntervalSince1970, 0)
    }

    func testSignInWithAppleSavesTheToken() async throws {
        StubProtocol.install { _ in .init(status: 201, body: Self.sessionJSON) }
        let (api, store) = client(token: nil)
        try await api.signInWithApple(identityToken: "i", nonce: "n")
        XCTAssertEqual(store.load(), "new-token")
    }

    func testFailedSignInSavesNothing() async {
        StubProtocol.install { _ in .init(status: 401, body: #"{"error":"invalid_link"}"#) }
        let (api, store) = client(token: nil)
        _ = try? await api.signIn(linkToken: "LT")
        XCTAssertNil(store.load())
    }

    func testSignOutClearsTheTokenOnSuccessAndNotFound() async throws {
        StubProtocol.install { _ in .init(status: 204, body: "") }
        var (api, store) = client()
        try await api.signOut()
        XCTAssertNil(store.load())

        StubProtocol.install { _ in .init(status: 404, body: #"{"error":"not_found"}"#) }
        (api, store) = client()
        do { try await api.signOut() } catch { XCTAssertEqual(error as? APIError, .notFound) }
        XCTAssertNil(store.load())
    }

    func testDeleteAccountClearsTheTokenOnSuccessAndNotFound() async throws {
        StubProtocol.install { _ in .init(status: 204, body: "") }
        var (api, store) = client()
        try await api.deleteAccount()
        XCTAssertNil(store.load())

        StubProtocol.install { _ in .init(status: 404, body: #"{"error":"not_found"}"#) }
        (api, store) = client()
        do { try await api.deleteAccount() } catch { XCTAssertEqual(error as? APIError, .notFound) }
        XCTAssertNil(store.load())
    }

    func testDeleteAccountKeepsTheTokenWhenRefused() async {
        StubProtocol.install { _ in .init(status: 409, body: #"{"error":"busy"}"#) }
        let (api, store) = client()
        do {
            try await api.deleteAccount()
            XCTFail("expected conflict")
        } catch {
            XCTAssertEqual(error as? APIError, .conflict("busy"))
        }
        XCTAssertEqual(store.load(), "tok-123")
    }

    // MARK: 401 unauthenticated (EAR-B26d)

    /// Counts hook firings from the main actor, so the closure needs no shared mutable state.
    @MainActor final class Fired { var count = 0 }

    func testUnauthenticatedOnAnyCallClearsTheTokenAndFiresTheHookOnce() async {
        StubProtocol.install { _ in .init(status: 401, body: #"{"error":"unauthenticated"}"#) }
        let (api, store) = client()
        let fired = Fired()
        api.unauthenticated.subscribe { fired.count += 1 }
        do {
            _ = try await api.episodes()
            XCTFail("expected a throw")
        } catch {
            XCTAssertEqual(error as? APIError, .unauthorized("unauthenticated"))
        }
        XCTAssertNil(store.load())
        let count = await fired.count
        XCTAssertEqual(count, 1)
    }

    func testInvalidTokenFromLinkAppleNeitherSignsOutNorFiresTheHook() async {
        StubProtocol.install { _ in .init(status: 401, body: #"{"error":"invalid_token"}"#) }
        let (api, store) = client()
        let fired = Fired()
        api.unauthenticated.subscribe { fired.count += 1 }
        do {
            try await api.linkApple(identityToken: "IT", nonce: "N")
            XCTFail("expected a throw")
        } catch {
            XCTAssertEqual(error as? APIError, .unauthorized("invalid_token"))
        }
        XCTAssertEqual(store.load(), "tok-123")
        let count = await fired.count
        XCTAssertEqual(count, 0)
    }

    // Tester's probes (EAR-B26d): only 401 `unauthenticated` on a bearer call signs out.

    func testInvalidLinkFromSignInWithATokenHeldNeitherClearsNorFires() async {
        StubProtocol.install { _ in .init(status: 401, body: #"{"error":"invalid_link"}"#) }
        let (api, store) = client()
        let fired = Fired()
        api.unauthenticated.subscribe { fired.count += 1 }
        _ = try? await api.signIn(linkToken: "LT")
        XCTAssertEqual(store.load(), "tok-123")
        let count = await fired.count
        XCTAssertEqual(count, 0)
    }

    func testOtherFailuresOnABearerCallNeitherClearNorFire() async {
        let replies: [(Int, String)] = [
            (401, #"{"error":"invalid_token"}"#),
            (401, ""),
            (404, #"{"error":"not_found"}"#),
            (403, #"{"error":"admin"}"#),
        ]
        for (status, body) in replies {
            StubProtocol.install { _ in .init(status: status, body: body) }
            let (api, store) = client()
            let fired = Fired()
            api.unauthenticated.subscribe { fired.count += 1 }
            _ = try? await api.episodes()
            XCTAssertEqual(store.load(), "tok-123", "\(status) \(body)")
            let count = await fired.count
            XCTAssertEqual(count, 0, "\(status) \(body)")
        }
    }
}
