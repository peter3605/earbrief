// EAR-B52, the tester's checks: the hosted screens as VoiceOver and a small phone get them, messages
// that must not travel between screens, and what is never logged.
import SwiftUI
import XCTest
@testable import Earbrief

@MainActor
final class TesterB52ScreenTests: XCTestCase {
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

    // MARK: VoiceOver and targets

    func testTheChipsSayTheirNameStateAndDescription() async throws {
        let window = try await show("ready", "mix")
        let topics = try await SampleAPI(data: SampleData(scenario: .ready)).topics()
        XCTAssertTrue(topics.contains(where: \.chosen) && topics.contains { !$0.chosen })
        for topic in topics {
            let chip = try element(topic.name, in: window)
            XCTAssertTrue(chip.accessibilityTraits.contains(.button), topic.name)
            XCTAssertEqual(chip.accessibilityTraits.contains(.selected), topic.chosen, topic.name)
            XCTAssertEqual(chip.accessibilityHint, topic.description, topic.name)
            assertTarget(chip, topic.name)
        }
    }

    func testTheWordsAndTheAddButtonAsVoiceOverGetsThem() async throws {
        let window = try await show("ready", "mix")
        assertTarget(try element("Settings", in: window), "Settings")
        let add = try element("Add", in: window)
        assertTarget(add, "Add")
        XCTAssertTrue(add.accessibilityTraits.contains(.notEnabled), "nothing typed")
        XCTAssertEqual(try element("More harbours", in: window).accessibilityValue, "1")
        XCTAssertEqual(try element("More tide gates and flood walls", in: window).accessibilityValue, "0")
    }

    /// The box is drawn 52 high; the part of it that takes a touch must be at least 44.
    func testTheTextFieldsAreBigEnoughToTouch() async throws {
        for (screen, label) in [("mix", "Say what you want to change"), ("time-zone", "Search time zones")] {
            let window = try await show("ready", screen)
            assertTarget(try element(label, in: window), label)
            window.isHidden = true
        }
    }

    func testTheSettingsRowsSayTheirValueAndAreBigEnough() async throws {
        let window = try await show("ready", "settings")
        for label in ["Your mix", "Podcast app", "Privacy and terms", "Sign out", "Delete account", "Import podcasts you follow"] {
            let all = found(window).filter { $0.accessibilityLabel == label && $0.accessibilityTraits.contains(.button) }
            let item = try XCTUnwrap(all.first, "\(label) in \(found(window).compactMap(\.accessibilityLabel))")
            assertTarget(item, label)
        }
        for part in ["New York", "Not linked", "sample@example.com"] {
            XCTAssertTrue(found(window).contains { ($0.accessibilityLabel ?? "").contains(part) }, part)
        }
    }

    func testTheSavedZoneIsMarkedAndInSight() async throws {
        let window = try await show("ready", "time-zone")
        let row = try element("America/New York", in: window)
        XCTAssertTrue(row.accessibilityTraits.contains(.selected))
        XCTAssertTrue(CGRect(origin: .zero, size: Self.size).contains(row.accessibilityFrame))
        XCTAssertFalse(try element("Africa/Abidjan", in: window).accessibilityTraits.contains(.selected))
    }

    // MARK: the largest text

    func testAtTheLargestTextOnTheSEEverythingCanBeReached() async throws {
        let needed: [(String, [String])] = [
            ("mix", ["Settings", "Sports", "Say what you want to change", "Add", "More tide gates and flood walls"]),
            ("settings", ["Podcast app", "Privacy and terms", "Sign out", "Delete account"]),
            ("another-app", ["Make a new link"]),
            ("import", ["Choose a file"]),
        ]
        for (screen, labels) in needed {
            let window = try await show("ready", screen, largest: true)
            for label in labels { try await reach(label, in: window, screen) }
            window.isHidden = true
        }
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

    // MARK: the boxed field (fix round 2)

    /// The page's editor, being typed in.
    private func editor(_ window: UIWindow) async throws -> UITextView {
        let field = try XCTUnwrap(found(window).compactMap { $0 as? UITextView }.first)
        XCTAssertTrue(field.becomeFirstResponder())
        try await Task.sleep(for: .milliseconds(300))
        return field
    }

    private func type(_ text: String, in field: UITextView) async throws {
        field.insertText(text)
        try await Task.sleep(for: .milliseconds(500))
    }

    func testVoiceOverGetsTheFieldsLabelAndWordsAndNoPlaceholder() async throws {
        for (screen, label, prompt) in [
            ("mix", "Say what you want to change", "Less celebrity news"), ("time-zone", "Search time zones", "Search"),
        ] {
            let window = try await show("ready", screen)
            let field = try await editor(window)
            try await type("York", in: field)
            let named = found(window).filter { $0.isAccessibilityElement && $0.accessibilityLabel == label }
            XCTAssertEqual(Set(named.map { ObjectIdentifier($0) }).count, 1, "\(label) is one stop")
            XCTAssertEqual(named.first?.accessibilityValue, "York", label)
            XCTAssertFalse(found(window).contains { $0.isAccessibilityElement && $0.accessibilityLabel == prompt }, prompt)
            XCTAssertFalse(found(window).contains { $0.isAccessibilityElement && $0.accessibilityLabel == "York" }, "the sizing copy")
            window.isHidden = true
        }
    }

    /// The editor does not scroll, so it must be as tall as its words or some are out of sight.
    func testTheFieldGrowsWithItsWords() async throws {
        let long = String(repeating: "Less about transfer gossip and more about tide gates. ", count: 8)
        let tries = ["One line", long, "First\nSecond\nThird\n", String(repeating: "unbroken", count: 30)]
        for largest in [false, true] {
            for words in tries {
                let window = try await show("ready", "mix", largest: largest)
                let field = try await editor(window)
                try await type(words, in: field)
                XCTAssertEqual(field.text, words)
                let needed = field.sizeThatFits(CGSize(width: field.bounds.width, height: .infinity)).height
                XCTAssertGreaterThanOrEqual(field.bounds.height + 1, needed, "largest \(largest): \(words.prefix(20))")
                window.isHidden = true
            }
        }
    }

    func testTheFieldStopsAtTheLimitAndKeepsTheStart() async throws {
        let window = try await show("ready", "mix")
        let field = try await editor(window)
        let words = String(repeating: "abcdefghi ", count: 200)
        XCTAssertEqual(words.count, RulesModel.maxText)
        try await type(words, in: field)
        XCTAssertEqual(field.text, words)
        try await type("over", in: field)
        XCTAssertEqual(field.text, words)
    }

    func testReturnEndsASearchAndStartsALineInTheWords() async throws {
        let search = try await show("ready", "time-zone")
        let query = try await editor(search)
        XCTAssertEqual(query.keyboardType, .default)
        XCTAssertEqual(query.autocorrectionType, .no)
        try await type("New York", in: query)
        try await type("\n", in: query)
        XCTAssertEqual(query.text, "New York")
        XCTAssertFalse(query.isFirstResponder)
        XCTAssertNoThrow(try element("America/New York", in: search))
        search.isHidden = true

        let mix = try await show("ready", "mix")
        let words = try await editor(mix)
        XCTAssertEqual(words.keyboardType, .default)
        try await type("Less golf", in: words)
        try await type("\n", in: words)
        try await type("More tennis", in: words)
        XCTAssertEqual(words.text, "Less golf\nMore tennis")
        XCTAssertTrue(words.isFirstResponder)
        XCTAssertFalse(try element("Add", in: mix).accessibilityTraits.contains(.notEnabled))
    }

    // MARK: messages stay on their own screen

    private func failedAuth() async -> AuthModel {
        let api = FakeAPI()
        api.meResult = .success(sampleMe)
        api.linkAppleResult = .failure(APIError.conflict("apple_conflict"))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        await auth.linkApple(identityToken: "i", nonce: "n")
        XCTAssertEqual(auth.message, "That Apple ID is linked to a different account.")
        return auth
    }

    func testAnOldMessageIsGoneWhenSettingsOrAppleOpens() async throws {
        let settings = await failedAuth()
        _ = try await window(SettingsView(auth: settings, importing: ImportModel(api: FakeAPI())))
        XCTAssertNil(settings.message)
        let apple = await failedAuth()
        _ = try await window(AppleLinkView(auth: apple))
        XCTAssertNil(apple.message)
    }

    func testAMessageMadeOnTheScreenStaysThere() async throws {
        let api = FakeAPI()
        api.meResult = .success(sampleMe)
        api.deleteResult = .failure(APIError.conflict("busy"))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        let window = try await window(SettingsView(auth: auth, importing: ImportModel(api: api)))
        await auth.deleteAccount()
        try await Task.sleep(for: .milliseconds(400))
        XCTAssertNotNil(try element("Your episode is being built. Try again in an hour.", in: window))
    }
}

@MainActor
final class TesterB52ModelTests: XCTestCase {
    private final class Login { var live = true }

    /// EI-4 in the brief: a reply that lands after the login ended changes nothing.
    func testAFailureThatLandsAfterSignOutSaysNothing() async {
        let api = FakeAPI()
        let held = Held()
        let heard = Heard()
        let login = Login()
        api.topicsResult = .success([topic("world", chosen: true), topic("tech")])
        let model = TopicsModel(api: api, isLive: { login.live }, announce: heard.hear)
        await model.load()
        api.setTopicsHook = { await held.wait() }
        api.setTopicsResult = .failure(APIError.transport)
        model.tap("tech")
        await held.reached(1)
        login.live = false
        held.release()
        await model.saving?.value
        XCTAssertNil(model.message)
        XCTAssertTrue(heard.sentences.isEmpty)
    }

    func testTappingBackDuringASaveSendsTheOriginalChoiceAgain() async {
        let api = FakeAPI()
        let held = Held()
        api.topicsResult = .success([topic("world", chosen: true), topic("tech")])
        let model = TopicsModel(api: api, announce: { _ in })
        await model.load()
        api.setTopicsHook = { await held.wait() }
        model.tap("tech")
        await held.reached(1)
        model.tap("tech")
        held.release()
        await held.reached(2)
        held.release()
        await model.saving?.value
        XCTAssertEqual(api.setTopicsSent, [["world", "tech"], ["world"]])
        XCTAssertEqual(model.saved, ["world"])
    }

    // Fix round 3, through the models as the app makes them and a real sign-out.

    /// EI-4: `MixModels` hands the words model the login it was made for.
    func testTheAppsOwnWordsModelIgnoresRepliesAfterSignOut() async {
        let replies: [Result<RuleAdded, Error>] = [
            .success(RuleAdded(status: "added", preferenceID: 1, ruleCount: 1)), .failure(APIError.transport),
        ]
        for reply in replies {
            let api = FakeAPI()
            let held = Held()
            api.meResult = .success(sampleMe)
            api.rulesResults = [.success([ruleGroup()])]
            api.addRuleResult = reply
            let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
            await auth.start()
            let words = MixModels().models(auth: auth, api: api).words
            await words.load()
            XCTAssertEqual(words.groups.count, 1, "live while signed in")
            words.draft = "less golf"
            api.addRuleHook = { await held.wait() }
            let adding = Task { await words.add() }
            await held.reached(1)
            await auth.signOut()
            await auth.signInWithApple(identityToken: "i", nonce: "n")
            held.release()
            await adding.value
            XCTAssertNil(words.message)
            XCTAssertEqual(words.draft, "less golf")
            XCTAssertEqual(api.rulesCalls, 1, "the next login's words are not asked for")
        }
    }

    func testTheAppsOwnWordsModelIgnoresALoadAndASwitchAfterSignOut() async {
        let api = FakeAPI()
        let held = Held()
        api.meResult = .success(sampleMe)
        api.rulesResults = [.success([ruleGroup()]), .success([ruleGroup(id: 9)])]
        api.setRuleResult = .failure(APIError.transport)
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        let words = MixModels().models(auth: auth, api: api).words
        await words.load()
        api.rulesHook = { await held.wait() }
        api.setRuleHook = { await held.wait() }
        let loading = Task { await words.load() }
        await held.reached(1)
        let switching = Task { await words.toggle(preferenceID: 1, index: 0) }
        await held.reached(2)
        let shown = words.groups
        await auth.signOut()
        held.release()
        held.release()
        await loading.value
        await switching.value
        XCTAssertEqual(words.groups, shown)
        XCTAssertNil(words.message)
        XCTAssertNil(words.loadError)
    }

    /// The new zone is in the file, so it shows at the next launch even with no network.
    func testASavedZoneIsThereAtTheNextLaunchWithNoNetwork() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let file = folder.appendingPathComponent("saved.json")
        let downloads = DownloadStore(directory: folder.appendingPathComponent("E"))
        let api = FakeAPI()
        api.meResult = .success(sampleMe)
        let auth = AuthModel(
            api: api, tokens: MemoryTokenStore(token: "t"), saved: SavedEpisodes(fileURL: file, downloads: downloads))
        await auth.start()
        let model = TimeZoneModel(api: api, isLive: auth.liveLogin(), apply: { auth.timeZoneSaved($0) })
        let ok = await model.save("Asia/Tokyo")
        XCTAssertTrue(ok)

        api.meResult = .failure(APIError.transport)
        let next = AuthModel(
            api: api, tokens: MemoryTokenStore(token: "t"), saved: SavedEpisodes(fileURL: file, downloads: downloads))
        await next.start()
        guard case .signedIn(let me) = next.state else { return XCTFail("not signed in from the copy") }
        XCTAssertEqual(me.listener?.timeZone, "Asia/Tokyo")
        XCTAssertEqual(me.email, sampleMe.email)
    }
}

/// EI-8: the private link, typed words, OPML and show titles are never logged, because the app's
/// source writes no log at all outside the sample code.
final class TesterB52LoggingTests: XCTestCase {
    func testTheAppWritesNoLogLines() throws {
        let sources = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("Earbrief")
        let logging = try NSRegularExpression(pattern: #"\b(print|debugPrint|dump|NSLog|os_log|Logger)\s*\("#)
        let files = try XCTUnwrap(FileManager.default.enumerator(at: sources, includingPropertiesForKeys: nil))
            .compactMap { $0 as? URL }.filter { $0.pathExtension == "swift" && !$0.path.contains("/Sample/") }
        XCTAssertGreaterThan(files.count, 30)
        for file in files {
            for line in try String(contentsOf: file, encoding: .utf8).components(separatedBy: "\n") {
                XCTAssertNil(
                    logging.firstMatch(in: line, range: NSRange(line.startIndex..., in: line)),
                    "\(file.lastPathComponent): \(line)")
            }
        }
    }
}
