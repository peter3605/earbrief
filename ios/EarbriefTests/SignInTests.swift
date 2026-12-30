// EAR-B53: sign-in's paste field and focus, the no-invite screen, and the sign-up sample screens.
import XCTest
@testable import Earbrief

@MainActor
final class SignInTests: XCTestCase {
    private let api = FakeAPI()
    private let heard = Heard()

    private func model(token: String? = nil) -> AuthModel {
        AuthModel(api: api, tokens: MemoryTokenStore(token: token), announce: heard.hear)
    }

    func testIHaveALinkOpensThePasteFieldAndAsksForFocus() {
        let auth = model()
        XCTAssertFalse(auth.isPasting)
        auth.showPasteField()
        XCTAssertTrue(auth.isPasting)
        XCTAssertFalse(auth.linkRequested, "nothing was sent, so no sentence says one was")
        XCTAssertEqual(auth.focusRequest, .link)
        auth.focusDone()
        XCTAssertNil(auth.focusRequest)
        auth.showEmailField()
        XCTAssertFalse(auth.isPasting)
    }

    func testAskingForALinkOpensThePasteFieldWithTheSentence() async {
        let auth = model()
        await auth.sendLink(email: " made-up@example.com ")
        XCTAssertTrue(auth.isPasting)
        XCTAssertTrue(auth.linkRequested)
        XCTAssertEqual(auth.focusRequest, .link)
        XCTAssertEqual(heard.sentences, [AuthModel.linkSent])
        // The server answers an address with no invite the same way, and so does the app.
        XCTAssertFalse(auth.notInvited)
        XCTAssertNil(auth.message)
    }

    func testAFailedRequestKeepsTheEmailFieldAndSaysSo() async {
        api.requestLinkResult = .failure(APIError.transport)
        let auth = model()
        await auth.sendLink(email: "made-up@example.com")
        XCTAssertFalse(auth.isPasting)
        XCTAssertFalse(auth.linkRequested)
        XCTAssertNil(auth.focusRequest)
        XCTAssertEqual(auth.message, "Can't reach earbrief. Check your connection.")
        XCTAssertEqual(heard.sentences, ["Can't reach earbrief. Check your connection."])
    }

    func testNoInviteFromAppleShowsItsScreenAndTheWayBack() async {
        api.signInResult = .failure(APIError.forbidden("not_invited"))
        let auth = model()
        await auth.start()
        await auth.signInWithApple(identityToken: "i", nonce: "n")
        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertTrue(auth.notInvited)
        XCTAssertNil(auth.message)
        XCTAssertEqual(heard.sentences, ["You need an invite"])
        auth.useInviteEmail()
        XCTAssertFalse(auth.notInvited)
        XCTAssertFalse(auth.isPasting)
        XCTAssertEqual(auth.focusRequest, .email)
    }

    func testTheWaitlistIsOnTheServer() {
        XCTAssertEqual(
            NoInviteView.waitlist(base: URL(string: "https://earbrief.example.test")!).absoluteString,
            "https://earbrief.example.test/waitlist")
    }

    func testOtherFailuresStayOnSignInAndAreAnnounced() async {
        api.signInResult = .failure(APIError.unauthorized("invalid_link"))
        let auth = model()
        await auth.signIn(pastedLink: "https://x.test/signin#t=abc")
        XCTAssertFalse(auth.notInvited)
        XCTAssertEqual(heard.sentences, [auth.message].compactMap(\.self))
        XCTAssertNotNil(auth.message)
        auth.signInAppleFailed()
        XCTAssertEqual(auth.message, "Sign in with Apple did not work. Try again.")
        XCTAssertEqual(heard.sentences.last, auth.message)
    }

    func testTheEndOfASessionForgetsThePasteField() async {
        api.meResult = .success(sampleMe)
        let auth = model(token: "t")
        await auth.start()
        auth.showPasteField()
        await auth.signOut()
        XCTAssertFalse(auth.isPasting)
        XCTAssertFalse(auth.linkRequested)
        XCTAssertNil(auth.focusRequest)
    }

    func testTheBarsShrinkOnASmallScreen() {
        XCTAssertEqual(SignInBars.height(screen: 900, rest: 500), 196)
        XCTAssertEqual(SignInBars.height(screen: 667, rest: 520), 147)
        XCTAssertEqual(SignInBars.height(screen: 667, rest: 700), 96)
    }

    #if DEBUG
    func testEachSignInAndSignUpSampleScreenReachesItsState() async throws {
        let screens: [SampleScreen] = [
            .signIn, .signInLink, .noInvite, .pickTopics, .pickApp, .connect, .noListener,
        ]
        for screen in screens {
            let sample = SampleApp(request: SampleRequest(scenario: .ready, screen: screen))
            if screen != .noListener { await sample.showScreen() }
            if screen == .noListener { await sample.auth.start() }
            switch screen {
            case .signIn, .signInLink, .noInvite:
                XCTAssertEqual(AppRoute.for(sample.auth.state), .signedOut)
                XCTAssertEqual(sample.auth.isPasting, screen == .signInLink)
                XCTAssertEqual(sample.auth.notInvited, screen == .noInvite)
            case .pickTopics:
                XCTAssertEqual(sample.onboarding?.step, .topics)
                XCTAssertEqual(sample.onboarding?.canContinue, true)
            case .pickApp:
                XCTAssertEqual(sample.onboarding?.step, .app)
            case .connect:
                XCTAssertEqual(sample.onboarding?.step, .connect)
                XCTAssertEqual(sample.onboarding?.app, .overcast)
                XCTAssertEqual(sample.onboarding?.feedURL, "https://example.com/feed/made-up-private-link.xml")
            default:
                XCTAssertEqual(AppRoute.for(sample.auth.state), .noListener)
            }
        }
    }
    #endif
}
