import XCTest
@testable import Earbrief

/// Added by the tester for EAR-B27a: every authed route without a token, token handling on
/// transport failures, and AuthModel's Apple paths.
final class TesterAPIClientTests: XCTestCase {
    let base = URL(string: "https://api.example.test")!

    func client(token: String?) -> (APIClient, MemoryTokenStore) {
        let store = MemoryTokenStore(token: token)
        return (APIClient(baseURL: base, tokens: store, session: StubProtocol.session()), store)
    }

    /// Every route that needs a bearer throws notSignedIn with no token and sends nothing.
    func testEveryAuthedRouteWithNoTokenThrowsNotSignedInAndSendsNothing() async {
        StubProtocol.install { _ in .init(status: 200) }
        let (api, _) = client(token: nil)
        let calls: [(String, () async throws -> Void)] = [
            ("me", { _ = try await api.me() }),
            ("linkApple", { try await api.linkApple(identityToken: "i", nonce: "n") }),
            ("deleteAccount", { try await api.deleteAccount() }),
            ("topics", { _ = try await api.topics() }),
            ("setTopics", { _ = try await api.setTopics(["world"]) }),
            ("rules", { _ = try await api.rules() }),
            ("addRule", { _ = try await api.addRule(text: "x") }),
            ("setRule", { try await api.setRule(preferenceID: 1, index: 0, active: true) }),
            ("episodes", { _ = try await api.episodes() }),
            ("episode", { _ = try await api.episode(id: 1) }),
            ("rate", { _ = try await api.rate(episodeID: 1, segmentID: 1, rating: 1) }),
            ("newFeedLink", { _ = try await api.newFeedLink() }),
            ("onboardingAbout", {
                _ = try await api.onboardingAbout(want: "w", dontWant: "", opml: nil, timeZone: nil)
            }),
            ("firstEpisode", { _ = try await api.firstEpisode() }),
        ]
        for (name, call) in calls {
            do {
                try await call()
                XCTFail("\(name): expected notSignedIn")
            } catch {
                XCTAssertEqual(error as? APIError, .notSignedIn, name)
            }
        }
        XCTAssertTrue(StubProtocol.sent.isEmpty, "requests were sent with no token")
        // Signing out with no token sends nothing either.
        try? await api.signOut()
        XCTAssertTrue(StubProtocol.sent.isEmpty)
    }

    /// The bearer sent is exactly the held token, and only routes marked as needing it carry it.
    func testBearerIsTheHeldToken() async throws {
        StubProtocol.install { _ in
            .init(status: 200, body: #"{"email":"a@example.com","status":"active","apple_linked":false,"listener":null}"#)
        }
        let (api, _) = client(token: "held-token")
        let me = try await api.me()
        XCTAssertNil(me.listener)
        XCTAssertEqual(
            StubProtocol.sent.last?.request.value(forHTTPHeaderField: "Authorization"), "Bearer held-token")
    }

    func testSignOutClearsTheTokenOnTransportError() async {
        StubProtocol.install { _ in .init(status: 0, error: URLError(.notConnectedToInternet)) }
        let (api, store) = client(token: "t")
        do {
            try await api.signOut()
            XCTFail("expected transport")
        } catch {
            XCTAssertEqual(error as? APIError, .transport)
        }
        XCTAssertNil(store.load())
        XCTAssertEqual(StubProtocol.sent.count, 1)
    }

    func testSignOutNotFoundThrowsNotFoundAndClears() async {
        StubProtocol.install { _ in .init(status: 404, body: #"{"error":"not_found"}"#) }
        let (api, store) = client(token: "t")
        do {
            try await api.signOut()
            XCTFail("expected notFound")
        } catch {
            XCTAssertEqual(error as? APIError, .notFound)
        }
        XCTAssertNil(store.load())
    }

    func testDeleteAccountNotFoundThrowsNotFoundAndClears() async {
        StubProtocol.install { _ in .init(status: 404, body: #"{"error":"not_found"}"#) }
        let (api, store) = client(token: "t")
        do {
            try await api.deleteAccount()
            XCTFail("expected notFound")
        } catch {
            XCTAssertEqual(error as? APIError, .notFound)
        }
        XCTAssertNil(store.load())
    }

    func testDeleteAccountKeepsTheTokenOnTransportErrorAndAdmin() async {
        StubProtocol.install { _ in .init(status: 0, error: URLError(.timedOut)) }
        var (api, store) = client(token: "t")
        _ = try? await api.deleteAccount()
        XCTAssertEqual(store.load(), "t")

        StubProtocol.install { _ in .init(status: 403, body: #"{"error":"admin"}"#) }
        (api, store) = client(token: "t")
        do {
            try await api.deleteAccount()
            XCTFail("expected forbidden")
        } catch {
            XCTAssertEqual(error as? APIError, .forbidden("admin"))
        }
        XCTAssertEqual(store.load(), "t")
    }

    /// EI-11: with APPLE_BUNDLE_ID unset the server answers 404; nothing is saved.
    func testAppleSignInNotFoundSavesNothing() async {
        StubProtocol.install { _ in .init(status: 404, body: #"{"detail":"Not Found"}"#) }
        let (api, store) = client(token: nil)
        do {
            try await api.signInWithApple(identityToken: "i", nonce: "n")
            XCTFail("expected notFound")
        } catch {
            XCTAssertEqual(error as? APIError, .notFound)
        }
        XCTAssertNil(store.load())
    }

    func testBaseURLWithTrailingSlashGivesOneSlash() async throws {
        StubProtocol.install { _ in .init(status: 202) }
        let store = MemoryTokenStore()
        let api = APIClient(
            baseURL: URL(string: "http://localhost:8000/")!, tokens: store, session: StubProtocol.session())
        try await api.requestSigninLink(email: "a@example.com")
        XCTAssertEqual(StubProtocol.sent.last?.request.url?.absoluteString, "http://localhost:8000/api/v1/signin-link")
    }
}

@MainActor
final class TesterAuthModelTests: XCTestCase {
    func model(token: String? = nil, _ configure: (FakeAPI) -> Void = { _ in }) -> (AuthModel, FakeAPI, MemoryTokenStore) {
        let api = FakeAPI()
        configure(api)
        let store = MemoryTokenStore(token: token)
        return (AuthModel(api: api, tokens: store), api, store)
    }

    func testSignOutClearsTokenWhenTheServerCallThrows() async {
        let (auth, api, store) = model(token: "t") {
            $0.meResult = .success(sampleMe)
            $0.signOutResult = .failure(APIError.transport)
        }
        await auth.start()
        await auth.signOut()
        XCTAssertEqual(api.signOutCalls, 1)
        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertNil(store.load())
    }

    func testOtherLaunchErrorKeepsTokenAndDoesNotSignIn() async {
        let (auth, _, store) = model(token: "t") { $0.meResult = .failure(APIError.server(503)) }
        await auth.start()
        XCTAssertEqual(auth.state, .checking)
        XCTAssertEqual(store.load(), "t")
        XCTAssertEqual(auth.loadError, "Something went wrong. Try again.")
    }

    /// EI-11: Apple sign-in answers 404 when it is off; the app says "Something went wrong".
    func testAppleSignInNotFoundShowsSomethingWentWrong() async {
        let (auth, api, _) = model { $0.signInResult = .failure(APIError.notFound) }
        await auth.signInWithApple(identityToken: "i", nonce: "n")
        XCTAssertNotEqual(auth.state, .signedIn(sampleMe))
        XCTAssertEqual(auth.message, "Something went wrong. Try again.")
        XCTAssertEqual(api.meCalls, 0)
    }

    func testAppleSignInNotInvitedShowsSentence() async {
        let (auth, _, _) = model { $0.signInResult = .failure(APIError.forbidden("not_invited")) }
        await auth.signInWithApple(identityToken: "i", nonce: "n")
        XCTAssertEqual(
            auth.message,
            "This Apple ID's email has no invite. Join the waitlist at earbrief.peterho.dev, or sign in with your invite's email.")
    }

    func testAppleSignInSuccessSignsIn() async {
        let (auth, _, _) = model { $0.meResult = .success(sampleMe) }
        await auth.signInWithApple(identityToken: "i", nonce: "n")
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
        XCTAssertNil(auth.message)
    }

    func testLinkAppleRefreshesMe() async {
        let linked = Me(email: sampleMe.email, status: "active", appleLinked: true, listener: sampleMe.listener)
        let (auth, api, _) = model(token: "t") { $0.meResult = .success(sampleMe) }
        await auth.start()
        api.meResult = .success(linked)
        await auth.linkApple(identityToken: "i", nonce: "n")
        XCTAssertEqual(auth.state, .signedIn(linked))
        XCTAssertNil(auth.message)
    }

    func testLinkAppleConflictShowsSentenceAndStaysSignedIn() async {
        let (auth, _, store) = model(token: "t") {
            $0.meResult = .success(sampleMe)
            $0.linkAppleResult = .failure(APIError.conflict("apple_conflict"))
        }
        await auth.start()
        await auth.linkApple(identityToken: "i", nonce: "n")
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
        XCTAssertEqual(store.load(), "t")
        XCTAssertEqual(auth.message, "That Apple ID is linked to a different account.")
    }

    func testAppleFailedShowsAppleSentence() {
        let (auth, _, _) = model()
        auth.appleFailed()
        XCTAssertEqual(auth.message, "Sign in with Apple did not work. Try again.")
    }

    func testDeleteAccountAdminShowsSentence() async {
        let (auth, _, _) = model(token: "t") {
            $0.meResult = .success(sampleMe)
            $0.deleteResult = .failure(APIError.forbidden("admin"))
        }
        await auth.start()
        await auth.deleteAccount()
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
        XCTAssertEqual(auth.message, "The admin account can't be deleted here.")
    }

    func testJunkPasteGetsItsOwnSentenceAndNoCall() async {
        let (auth, api, _) = model { $0.signInResult = .failure(APIError.server(500)) }
        await auth.signIn(pastedLink: "https://example.com/not-the-link")
        XCTAssertEqual(auth.message, "That doesn't look like the link from the email. Paste the whole link.")
        XCTAssertEqual(api.meCalls, 0)
        XCTAssertFalse(auth.isWorking)
    }

    /// No message the model can show contains a token or email it was given (EI-8).
    func testMessagesNeverEchoSecrets() async {
        let secret = "SECRETtokenSECRETtoken1234"
        let (auth, _, _) = model { $0.signInResult = .failure(APIError.unauthorized("invalid_link")) }
        await auth.signIn(pastedLink: "https://earbrief.peterho.dev/signin/confirm?t=\(secret)")
        XCTAssertFalse(auth.message?.contains(secret) ?? true)
        await auth.signInWithApple(identityToken: secret, nonce: secret)
        XCTAssertFalse(auth.message?.contains(secret) ?? true)
    }
}
