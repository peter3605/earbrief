// EAR-B53, the tester's checks: sign-in and sign-up as VoiceOver and a small phone get them, the
// account with no podcast, and a link the server refuses.
import AuthenticationServices
import SwiftUI
import XCTest
@testable import Earbrief

@MainActor
final class TesterB53ScreenTests: XCTestCase {
    /// The SE.
    private static let size = CGSize(width: 375, height: 667)

    override func setUp() async throws { try setAutomation(true) }
    override func tearDown() async throws { try setAutomation(false) }

    /// SwiftUI builds its accessibility tree only for an assistive client (see TesterB49Tests).
    private func setAutomation(_ on: Bool) throws {
        let library = try XCTUnwrap(
            dlopen((ProcessInfo.processInfo.environment["IPHONE_SIMULATOR_ROOT"] ?? "") + "/usr/lib/libAccessibility.dylib", RTLD_NOW))
        let symbol = try XCTUnwrap(dlsym(library, "_AXSSetAutomationEnabled"))
        unsafeBitCast(symbol, to: (@convention(c) (Int32) -> Void).self)(on ? 1 : 0)
    }

    private func elements(_ root: NSObject, depth: Int = 0) -> [NSObject] {
        guard depth < 40 else { return [] }
        var children = (root.accessibilityElements ?? []).compactMap { $0 as? NSObject }
        if children.isEmpty {
            let count = root.accessibilityElementCount()
            if count != NSNotFound, count > 0 {
                children = (0..<count).compactMap { root.accessibilityElement(at: $0) as? NSObject }
            }
        }
        if let view = root as? UIView { children += view.subviews }
        return [root] + children.flatMap { elements($0, depth: depth + 1) }
    }

    private func window(_ view: some View, largest: Bool = false) async throws -> UIWindow {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(origin: .zero, size: Self.size)
        let host = UIHostingController(rootView: view)
        host.traitOverrides.preferredContentSizeCategory = largest ? .accessibilityExtraExtraExtraLarge : .large
        window.rootViewController = host
        window.makeKeyAndVisible()
        addTeardownBlock { @MainActor in window.isHidden = true }
        try await Task.sleep(for: .milliseconds(1200))
        return window
    }

    private func show(_ scenario: String, _ screen: String, largest: Bool = false) async throws -> UIWindow {
        let request = try XCTUnwrap(SampleRequest.parse(["app", "-sample", scenario, "-screen", screen]))
        return try await window(SampleRootView(sample: SampleApp(request: request)), largest: largest)
    }

    private func found(_ window: UIWindow) -> [NSObject] { elements(window.rootViewController!.view) }

    private func element(_ label: String, in window: UIWindow) throws -> NSObject {
        let all = found(window)
        return try XCTUnwrap(
            all.first { $0.isAccessibilityElement && $0.accessibilityLabel == label }
                ?? all.first { $0.accessibilityLabel == label },
            "\(label) in \(all.compactMap(\.accessibilityLabel))")
    }

    private func assertTarget(_ item: NSObject, _ label: String) {
        // Half a point for rounding.
        XCTAssertGreaterThanOrEqual(item.accessibilityFrame.height, 43.5, label)
        XCTAssertGreaterThanOrEqual(item.accessibilityFrame.width, 43.5, label)
    }

    private func assertButtons(_ labels: [String], in window: UIWindow) throws {
        for label in labels {
            let item = try element(label, in: window)
            XCTAssertTrue(item.accessibilityTraits.contains(.button), label)
            assertTarget(item, label)
        }
    }

    /// Sign-in as after a tap on "I have a link". Not the `sign-in-link` sample: there the app's own
    /// launch check and the sample's race, and the later one closes the field.
    private func pasting(largest: Bool = false) async throws -> (UIWindow, AuthModel) {
        let auth = AuthModel(api: FakeAPI(), tokens: MemoryTokenStore(token: nil), announce: { _ in })
        await auth.start()
        let window = try await window(SignInView(auth: auth), largest: largest)
        XCTAssertFalse(found(window).contains { $0.accessibilityLabel == "Paste the link from your email" })
        XCTAssertTrue(try element("I have a link", in: window).accessibilityActivate())
        try await Task.sleep(for: .milliseconds(900))
        return (window, auth)
    }

    // MARK: labels, traits and targets

    func testSignInsButtonsAreLabelledAndBigEnough() async throws {
        let email = try await show("ready", "sign-in")
        try assertButtons(["Email me a link", "I have a link"], in: email)
        assertTarget(try element("Or use the email you were invited with", in: email), "email field")
        email.isHidden = true
        let (link, _) = try await pasting()
        try assertButtons(["Sign in", "Use my email instead"], in: link)
        link.isHidden = true
        let invite = try await show("ready", "no-invite")
        try assertButtons(["Use my invite's email"], in: invite)
        assertTarget(try element("Join the waitlist", in: invite), "Join the waitlist")
    }

    func testStepOnesChipsSayWhetherTheyAreTicked() async throws {
        let window = try await show("ready", "pick-topics")
        let topics = try await SampleAPI(data: SampleData(scenario: .ready)).topics()
        XCTAssertTrue(topics.contains(where: \.chosen) && topics.contains { !$0.chosen })
        for topic in topics {
            let chip = try element(topic.name, in: window)
            XCTAssertEqual(chip.accessibilityTraits.contains(.selected), topic.chosen, topic.name)
            assertTarget(chip, topic.name)
        }
        try assertButtons(["Sign out", "Continue with \(topics.filter(\.chosen).count) topics"], in: window)
    }

    func testStepTwoMarksOnlyInThisApp() async throws {
        let window = try await show("ready", "pick-app")
        let rows = found(window).filter { $0.isAccessibilityElement && $0.accessibilityTraits.contains(.button) }
        for name in ["In this app", "Apple Podcasts", "Overcast", "Pocket Casts", "Another app"] {
            let row = try XCTUnwrap(rows.first { ($0.accessibilityLabel ?? "").hasPrefix(name) }, name)
            XCTAssertEqual(row.accessibilityTraits.contains(.selected), name == "In this app", name)
            assertTarget(row, name)
        }
        try assertButtons(["Back", "Make my episode"], in: window)
    }

    // MARK: focus

    func testIHaveALinkMovesTheFocusToThePasteField() async throws {
        let (window, auth) = try await pasting()
        let field = try XCTUnwrap(found(window).compactMap { $0 as? UITextView }.first)
        XCTAssertTrue(field.isFirstResponder)
        XCTAssertNoThrow(try element("Paste the link from your email", in: window))
        XCTAssertNil(auth.focusRequest, "asked once")
    }

    func testUseMyInvitesEmailMovesTheFocusToTheEmailField() async throws {
        let api = FakeAPI()
        api.signInResult = .failure(APIError.forbidden("not_invited"))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: nil), announce: { _ in })
        await auth.start()
        await auth.signInWithApple(identityToken: "i", nonce: "n")
        let window = try await window(SignInView(auth: auth))
        XCTAssertNoThrow(try element("You need an invite", in: window))
        XCTAssertTrue(try element("Use my invite's email", in: window).accessibilityActivate())
        try await Task.sleep(for: .milliseconds(900))
        let field = try XCTUnwrap(found(window).compactMap { $0 as? UITextView }.first)
        XCTAssertTrue(field.isFirstResponder)
        XCTAssertNoThrow(try element("Or use the email you were invited with", in: window))
    }

    // MARK: the largest text

    func testAtTheLargestTextOnTheSEEverythingCanBeReached() async throws {
        let needed: [(String, [String])] = [
            ("sign-in", ["Email me a link", "I have a link", "Earbrief is invite-only for now."]),
            ("no-invite", ["Use my invite's email", "Join the waitlist"]),
            ("pick-topics", ["Sign out", "Sports", "Continue with 4 topics"]),
            ("pick-app", ["Back", "Change time zone", "Make my episode"]),
            ("connect", ["Open Overcast", "Copy link", "Go to my episode"]),
            ("no-listener", ["Check again", "Sign out"]),
        ]
        for (screen, labels) in needed {
            let window = try await show("ready", screen, largest: true)
            for label in labels { try await reach(label, in: window, screen) }
            window.isHidden = true
        }
        let (window, _) = try await pasting(largest: true)
        for label in ["Sign in", "Use my email instead"] { try await reach(label, in: window, "paste") }
    }

    /// Scrolls until the element is wholly inside the page, or taller than it and across its middle.
    private func reach(_ label: String, in window: UIWindow, _ screen: String) async throws {
        let scroll = try XCTUnwrap(
            found(window).compactMap { $0 as? UIScrollView }
                .filter { $0.window != nil && $0.bounds.width > 300 && !($0 is UICollectionView) }
                .max { $0.contentSize.height < $1.contentSize.height }, screen)
        let page = scroll.convert(scroll.bounds, to: nil)
        XCTAssertLessThanOrEqual(scroll.contentSize.width, scroll.bounds.width + 1, "\(screen) scrolls sideways")
        var offset = -scroll.adjustedContentInset.top
        while true {
            scroll.setContentOffset(CGPoint(x: 0, y: offset), animated: false)
            try await Task.sleep(for: .milliseconds(120))
            for item in found(window) where item.accessibilityLabel == label {
                let frame = item.accessibilityFrame
                guard frame.height > 0, frame.minX >= -1, frame.maxX <= Self.size.width + 1 else { continue }
                if frame.minY >= page.minY - 1, frame.maxY <= page.maxY + 1 { return }
                if frame.height > page.height, frame.minY < page.midY, frame.maxY > page.midY { return }
            }
            let bottom = max(0, scroll.contentSize.height + scroll.adjustedContentInset.bottom - scroll.bounds.height)
            if offset >= bottom { break }
            offset = min(offset + 80, bottom)
        }
        XCTFail("\(screen): \(label) is never on screen; there: \(found(window).compactMap(\.accessibilityLabel))")
    }

    // MARK: the connect screen with no link (EI-11)

    func testWithNoPrivateLinkTheConnectScreenSaysSo() async throws {
        let api = FakeAPI()
        api.topicsResult = .success([topic("world", chosen: true)])
        api.aboutResult = .success(nil)
        let model = OnboardingModel(api: api, timeZone: "UTC", announce: { _ in }, copy: { _ in }, refresh: { nil })
        await model.loadTopics()
        await model.nextFromTopics()
        model.app = .overcast
        await model.makeEpisode()
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: nil), announce: { _ in })
        let window = try await window(OnboardingView(auth: auth, model: model))
        XCTAssertNoThrow(try element("Other podcast apps aren't available right now", in: window))
        XCTAssertNoThrow(try element("You're set up. Listen in the Today tab.", in: window))
        try assertButtons(["Go to my episode"], in: window)
        let labels = found(window).compactMap(\.accessibilityLabel)
        XCTAssertFalse(labels.contains { $0.contains("Copy") || $0.contains("Open ") }, "\(labels)")
    }

    // MARK: signed in, with no podcast

    func testNoPodcastSaysWhoIsSignedInAndBothButtonsWork() async throws {
        let api = FakeAPI()
        api.meResult = .success(sampleMe)
        let tokens = MemoryTokenStore(token: "t")
        let auth = AuthModel(api: api, tokens: tokens, announce: { _ in })
        await auth.start()
        let window = try await window(NoListenerView(auth: auth))
        XCTAssertNoThrow(try element("This account isn't set up yet", in: window))
        XCTAssertTrue(found(window).contains { ($0.accessibilityLabel ?? "").contains("signed in as \(sampleMe.email),") })
        try assertButtons(["Check again", "Sign out"], in: window)

        let before = api.meCalls
        XCTAssertTrue(try element("Check again", in: window).accessibilityActivate())
        try await Task.sleep(for: .milliseconds(500))
        XCTAssertEqual(api.meCalls, before + 1)

        api.meResult = .failure(APIError.transport)
        XCTAssertTrue(try element("Check again", in: window).accessibilityActivate())
        try await Task.sleep(for: .milliseconds(500))
        XCTAssertTrue(found(window).contains { ($0.accessibilityLabel ?? "").contains("Can't reach earbrief.") }, "a failed check says so")

        XCTAssertTrue(try element("Sign out", in: window).accessibilityActivate())
        try await Task.sleep(for: .milliseconds(500))
        XCTAssertEqual(auth.state, .signedOut)
    }
}

@MainActor
final class TesterB53SignInTests: XCTestCase {
    /// Apple gets the hash; the raw value is what the app keeps for the server.
    func testApplesRequestCarriesTheHashOfTheNonceKept() {
        let request = ASAuthorizationAppleIDProvider().createRequest()
        let raw = AppleSignIn.configure(request)
        XCTAssertEqual(request.nonce, AppleSignIn.hashedNonce(raw))
        XCTAssertNotEqual(request.nonce, raw)
        XCTAssertEqual(request.requestedScopes, [.email])
    }

    /// `SignInTests` pastes a link the app itself refuses; this one reaches the server.
    func testALinkTheServerRefusesIsSaidOnceAndDiffersFromABadPaste() async {
        let api = FakeAPI()
        api.signInResult = .failure(APIError.unauthorized("invalid_link"))
        let heard = Heard()
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: nil), announce: heard.hear)
        await auth.start()
        auth.showPasteField()
        await auth.signIn(pastedLink: "https://x.test/signin/confirm?t=made-up-token-000000000000")
        let refused = auth.message
        XCTAssertNotNil(refused)
        XCTAssertEqual(heard.sentences, [refused].compactMap(\.self))
        XCTAssertTrue(auth.isPasting, "the field stays for another try")
        XCTAssertFalse(auth.notInvited)
        XCTAssertFalse((refused ?? "").contains("made-up-token"))
        await auth.signIn(pastedLink: "not a link")
        XCTAssertNotEqual(auth.message, refused)
    }
}
