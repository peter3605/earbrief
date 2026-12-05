import XCTest
@testable import Earbrief

@MainActor
final class AuthModelTests: XCTestCase {
    func model(token: String? = nil, _ configure: (FakeAPI) -> Void = { _ in }) -> (AuthModel, FakeAPI, MemoryTokenStore) {
        let api = FakeAPI()
        configure(api)
        let store = MemoryTokenStore(token: token)
        return (AuthModel(api: api, tokens: store), api, store)
    }

    func testStartsChecking() {
        let (auth, _, _) = model()
        XCTAssertEqual(auth.state, .checking)
    }

    func testNoTokenIsSignedOutWithoutCallingMe() async {
        let (auth, api, _) = model()
        await auth.start()
        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertEqual(api.meCalls, 0)
    }

    func testTokenAndMeIsSignedIn() async {
        let (auth, _, _) = model(token: "t") { $0.meResult = .success(sampleMe) }
        await auth.start()
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
    }

    func testNotFoundFromMeClearsTokenAndSignsOut() async {
        let (auth, _, store) = model(token: "t") { $0.meResult = .failure(APIError.notFound) }
        await auth.start()
        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertNil(store.load())
    }

    func testTransportErrorKeepsTokenAndOffersRetry() async {
        let (auth, api, store) = model(token: "t") { $0.meResult = .failure(APIError.transport) }
        await auth.start()
        XCTAssertEqual(auth.state, .checking)
        XCTAssertEqual(store.load(), "t")
        XCTAssertEqual(auth.loadError, "Can't reach earbrief. Check your connection.")
        api.meResult = .success(sampleMe)
        await auth.start()
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
        XCTAssertNil(auth.loadError)
    }

    func testSentences() {
        let table: [(APIError, String)] = [
            (.unauthorized("invalid_link"), "That link has expired or was already used. Ask for a new one."),
            (.unauthorized("invalid_token"), "Sign in with Apple did not work. Try again."),
            (.forbidden("not_invited"), "This Apple ID's email has no invite. Join the waitlist at earbrief.peterho.dev, or sign in with your invite's email."),
            (.conflict("apple_conflict"), "That Apple ID is linked to a different account."),
            (.forbidden("admin"), "The admin account can't be deleted here."),
            (.conflict("busy"), "Your episode is being built. Try again in an hour."),
            (.rateLimited, "Too many tries. Wait an hour and try again."),
            (.transport, "Can't reach earbrief. Check your connection."),
            (.server(500), "Something went wrong. Try again."),
            (.notFound, "Something went wrong. Try again."),
            (.decoding, "Something went wrong. Try again."),
            (.unauthorized(nil), "Something went wrong. Try again."),
            (.conflict("other"), "Something went wrong. Try again."),
        ]
        for (error, sentence) in table {
            XCTAssertEqual(AuthModel.sentence(for: error), sentence, "\(error)")
        }
    }

    func testPastedLinkSignsIn() async {
        let (auth, _, _) = model { $0.meResult = .success(sampleMe) }
        await auth.signIn(pastedLink: " abcDEF123_-abcDEF123_-abcDEF123_-abcDEF123_ ")
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
        XCTAssertNil(auth.message)
    }

    func testExpiredLinkShowsSentence() async {
        let (auth, _, _) = model { $0.signInResult = .failure(APIError.unauthorized("invalid_link")) }
        await auth.signIn(pastedLink: "abcDEF123_-abcDEF123_-abcDEF123_-abcDEF123_")
        XCTAssertEqual(auth.state, .checking)
        XCTAssertEqual(auth.message, "That link has expired or was already used. Ask for a new one.")
    }

    func testJunkPastedLinkMakesNoCall() async {
        let (auth, api, _) = model()
        await auth.signIn(pastedLink: "junk")
        XCTAssertNotNil(auth.message)
        XCTAssertEqual(api.meCalls, 0)
    }

    func testSendLinkRecordsRequestAndShowsErrors() async {
        let (auth, api, _) = model()
        await auth.sendLink(email: "a@example.com")
        XCTAssertTrue(auth.linkRequested)
        api.requestLinkResult = .failure(APIError.rateLimited)
        await auth.sendLink(email: "a@example.com")
        XCTAssertEqual(auth.message, "Too many tries. Wait an hour and try again.")
    }

    func testSignOutClearsTokenEvenWhenServerFails() async {
        let (auth, api, store) = model(token: "t") { $0.meResult = .success(sampleMe) }
        await auth.start()
        await auth.signOut()
        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertNil(store.load())
        XCTAssertEqual(api.signOutCalls, 1)
    }

    func testDeleteAccountSignsOut() async {
        let (auth, _, _) = model(token: "t") { $0.meResult = .success(sampleMe) }
        await auth.start()
        await auth.deleteAccount()
        XCTAssertEqual(auth.state, .signedOut)
    }

    func testDeleteAccountFailureKeepsSignedIn() async {
        let (auth, _, store) = model(token: "t") {
            $0.meResult = .success(sampleMe)
            $0.deleteResult = .failure(APIError.conflict("busy"))
        }
        await auth.start()
        await auth.deleteAccount()
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
        XCTAssertEqual(store.load(), "t")
        XCTAssertEqual(auth.message, "Your episode is being built. Try again in an hour.")
    }

    func testDeleteAccountNotFoundSignsOut() async {
        let (auth, _, store) = model(token: "t") {
            $0.meResult = .success(sampleMe)
            $0.deleteResult = .failure(APIError.notFound)
        }
        await auth.start()
        await auth.deleteAccount()
        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertNil(store.load())
    }
}
