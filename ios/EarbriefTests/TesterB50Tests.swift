// EAR-B50, tester: replies that land after the login ended, exact events for a block tapped in odd
// moments, a cold launch with no network, and the real screens at the largest text size.
import SwiftUI
import XCTest
@testable import Earbrief

/// Holds a fake's reply until `release` is called.
private struct Hold {
    let arrived: () async -> Void
    let wait: () async -> Void
    let release: () -> Void

    init() {
        let (arrivals, arrival) = AsyncStream.makeStream(of: Void.self)
        let (gate, opener) = AsyncStream.makeStream(of: Void.self)
        arrived = { for await _ in arrivals { return } }
        wait = {
            arrival.yield()
            for await _ in gate { return }
        }
        release = { opener.finish() }
    }
}

@MainActor
final class TesterB50Tests: XCTestCase {
    private var dir: URL!
    private var api: FakeAPI!
    private var queue: ListenQueue!
    private var players: [FakeAudioPlayer] = []
    private var tokens: MemoryTokenStore!

    private struct App {
        let saved: SavedEpisodes
        let downloads: DownloadStore
        let services: PlayerServices
        let auth: AuthModel
    }

    override func setUp() async throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        api = FakeAPI()
        api.meResult = .success(sampleMe)
        api.episodesResult = .success([newest])
        api.episodeResults = [5: .success(sampleDetail())]
        api.listenResults = [.failure(APIError.transport)]  // the queue keeps every event
        queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        tokens = MemoryTokenStore(token: "t")
        players = []
    }

    override func tearDown() async throws { try? FileManager.default.removeItem(at: dir) }

    private let newest = Episode(id: 5, date: "2026-12-05", title: "Friday", durationSeconds: 30)
    private var savedFile: URL { dir.appendingPathComponent("saved.json") }
    private var audioFile: URL { dir.appendingPathComponent("E/5.mp3") }
    private var events: [String] { queue.pending.map { "\($0.kind.rawValue) \($0.chapter)" } }

    /// The app's pieces read afresh from `dir`, as at a cold launch.
    private func launch() -> App {
        let downloads = DownloadStore(
            directory: dir.appendingPathComponent("E"), session: StubProtocol.session())
        let saved = SavedEpisodes(fileURL: savedFile, downloads: downloads)
        let services = PlayerServices(
            api: api, queue: queue, downloads: downloads, reachability: nil, saved: saved,
            makeAudioPlayer: { let made = FakeAudioPlayer(); self.players.append(made); return made },
            makeNowPlaying: { FakeNowPlaying() }, makeRemote: { FakeRemote() })
        let auth = AuthModel(api: api, tokens: tokens, saved: saved)
        auth.onSessionEnd = { services.clearLocalData() }
        return App(saved: saved, downloads: downloads, services: services, auth: auth)
    }

    /// Signs in, loads the list and downloads the newest episode, all online.
    private func usedOnline() async -> App {
        StubProtocol.install { _ in .init(status: 200, body: "audio") }
        let app = launch()
        await app.auth.start()
        await EpisodesModel(api: api, saved: app.saved).load()
        await app.services.open(episodeID: 5).value
        await app.services.current?.download()
        XCTAssertTrue(app.saved.isOnPhone(5))
        app.services.closeCurrent()
        queue.clear()
        return app
    }

    private func goOffline() {
        api.meResult = .failure(APIError.transport)
        api.episodesResult = .failure(APIError.transport)
        api.episodeResults = [5: .failure(APIError.transport)]
    }

    // MARK: a cold launch with no network

    func testAColdLaunchOfflineReachesTodayAndPlaysTheDownloadedFile() async throws {
        _ = await usedOnline()
        goOffline()
        let app = launch()
        await app.auth.start()
        XCTAssertEqual(app.auth.state, .signedIn(sampleMe))
        let model = EpisodesModel(api: api, saved: app.saved, hasNetwork: { false })
        await model.load()
        XCTAssertEqual(
            model.todayState(today: "2026-12-05", onPhone: app.saved.isOnPhone),
            .episode(newest, note: TodayState.offlineNote))
        guard case .offline(_, let card) = model.todayState(today: "2026-12-06", onPhone: app.saved.isOnPhone)
        else { return XCTFail("the next day is the offline screen") }
        XCTAssertEqual(card, newest)

        await app.services.open(episodeID: 5, atStory: 102).value
        let audio = try XCTUnwrap(players.last)
        XCTAssertEqual(audio.loaded, [audioFile])
        XCTAssertEqual(events, ["start 2"])
        XCTAssertEqual(audio.calls.suffix(2), ["seek 20.0", "play"])
    }

    // MARK: nothing outlives the login (EI-4)

    func testTheNextPersonToSignInFindsNothingOfTheFirst() async throws {
        let app = await usedOnline()
        await app.auth.signOut()
        XCTAssertFalse(FileManager.default.fileExists(atPath: savedFile.path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: audioFile.path))

        let second = Me(
            email: "b@example.com", status: "active", appleLinked: false,
            listener: ListenerInfo(name: "B", started: true, timeZone: "UTC"))
        api.meResult = .success(second)
        await app.auth.signInWithApple(identityToken: "i", nonce: "n")
        XCTAssertEqual(app.auth.state, .signedIn(second))
        let text = String(decoding: try Data(contentsOf: savedFile), as: UTF8.self)
        XCTAssertFalse(text.contains("a@example.com"))
        for saved in [app.saved, launch().saved] {
            XCTAssertEqual(saved.me, second)
            XCTAssertNil(saved.list)
            XCTAssertNil(saved.detail(5))
        }
        XCTAssertFalse(EpisodesModel(api: api, saved: app.saved).hasList)
    }

    /// Launched from the copy, the check runs again; the person signs out before it answers.
    func testTheCheckAgainLandingAfterSignOutDoesNotSignBackIn() async {
        _ = await usedOnline()
        goOffline()
        let app = launch()
        await app.auth.start()
        XCTAssertTrue(app.auth.isUnverified)

        api.meResult = .success(sampleMe)
        let hold = Hold()
        api.meHook = hold.wait
        let check = Task { await app.auth.recheck() }
        await hold.arrived()
        await app.auth.signOut()
        XCTAssertEqual(app.auth.state, .signedOut)
        hold.release()
        await check.value
        XCTAssertEqual(app.auth.state, .signedOut, "signed out stays signed out")
        XCTAssertNil(app.saved.me)
        XCTAssertFalse(FileManager.default.fileExists(atPath: savedFile.path))
    }

    /// Details from the copy have no link, so a download asks for one first; the login ends then.
    func testADownloadAskingForALinkWhenTheLoginEndsLeavesNoFile() async throws {
        _ = await usedOnline()
        goOffline()
        let app = launch()
        await app.auth.start()
        await app.services.open(episodeID: 5).value
        let player = try XCTUnwrap(app.services.current)
        XCTAssertEqual(player.detail?.audioURL, "")
        player.removeDownload()

        api.episodeResults = [5: .success(sampleDetail())]
        let hold = Hold()
        api.episodeHook = { _ in await hold.wait() }
        let download = Task { await player.download() }
        await hold.arrived()
        await app.auth.signOut()
        hold.release()
        await download.value
        XCTAssertFalse(FileManager.default.fileExists(atPath: audioFile.path), "the audio outlived the login")
        XCTAssertNil(app.saved.detail(5))
    }

    // MARK: a launch before the first unlock after a restart

    /// Locked at first, then readable, as the Keychain is around the first unlock.
    private final class UnlockingTokenStore: TokenStore, @unchecked Sendable {
        var locked = true
        func load() -> String? { locked ? nil : "t" }
        func lookup() -> TokenLookup { locked ? .locked : .token("t") }
        func save(_ token: String) {}
        func clear() { XCTFail("the token was cleared") }
    }

    /// The app's pieces with a Keychain that is locked until `unlock` is called.
    private func lockedLaunch() -> (app: App, unlock: () -> Void) {
        let made = launch()
        let store = UnlockingTokenStore()
        let auth = AuthModel(api: api, tokens: store, saved: made.saved)
        auth.onSessionEnd = {
            XCTFail("the login ended")
            made.services.clearLocalData()
        }
        let app = App(saved: made.saved, downloads: made.downloads, services: made.services, auth: auth)
        return (app, { store.locked = false })
    }

    func testTheRetryAfterTheFirstUnlockSignsInWithEverythingKept() async {
        _ = await usedOnline()
        for online in [false, true] {
            if online { api.meResult = .success(sampleMe) } else { goOffline() }
            let (app, unlock) = lockedLaunch()
            await app.auth.start()
            XCTAssertEqual(app.auth.state, .checking)
            XCTAssertNotNil(app.auth.loadError)
            unlock()
            await app.auth.start()
            XCTAssertNil(app.auth.loadError)
            XCTAssertEqual(app.auth.state, .signedIn(sampleMe), "online: \(online)")
            XCTAssertTrue(app.saved.isOnPhone(5), "online: \(online)")
        }
    }

    /// The app's files cannot be read before the first unlock either (their protection class is the
    /// token's), so they read as empty when the pieces are made. No permission to read stands in for
    /// that here. Once unlocked, what the files hold must still be there.
    func testFilesUnreadableBeforeTheFirstUnlockAreNotWrittenOver() async throws {
        // Episode 5 is on the phone and is not the newest, so no load brings its details back.
        let newer = Episode(id: 6, date: "2026-12-06", title: "Saturday", durationSeconds: 30)
        api.episodesResult = .success([newer, newest])
        _ = await usedOnline()
        let files = [savedFile]
        func permit(_ mode: Int) throws {
            for file in files {
                try FileManager.default.setAttributes([.posixPermissions: mode], ofItemAtPath: file.path)
            }
        }
        try permit(0)
        XCTAssertNil(try? Data(contentsOf: savedFile), "the stand-in for the lock works")
        let (app, unlock) = lockedLaunch()
        await app.auth.start()

        try permit(0o600)
        unlock()
        await app.auth.start()
        XCTAssertEqual(app.auth.state, .signedIn(sampleMe))
        await EpisodesModel(api: api, saved: app.saved).load()
        XCTAssertNotNil(launch().saved.detail(5), "the downloaded episode's details were lost")
    }

    private func readable(_ yes: Bool, _ files: URL...) throws {
        for file in files {
            try FileManager.default.setAttributes(
                [.posixPermissions: yes ? 0o600 : 0], ofItemAtPath: file.path)
        }
    }

    /// The first login's files were never readable; after it ends the next one finds only its own.
    func testTheNextLoginGetsNothingFromFilesThatWereNeverRead() async throws {
        _ = await usedOnline()
        try readable(false, savedFile)
        let store = SwitchingTokenStore()
        let made = launch()
        let auth = AuthModel(api: api, tokens: store, saved: made.saved)
        auth.onSessionEnd = { made.services.clearLocalData() }
        await auth.start()
        await auth.start()
        await auth.signOut()
        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertFalse(FileManager.default.fileExists(atPath: savedFile.path), "it went unread")

        store.answer = .token("second")
        await auth.signIn(pastedLink: "https://earbrief.peterho.dev/signin/confirm?t=abcdefghijklmnopqrstuvwxyz")
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
        let next = launch()
        XCTAssertNil(next.saved.list)
        XCTAssertNil(next.saved.detail(5))
        XCTAssertNil(next.downloads.localURL(for: 5))
    }

    // MARK: getting past a token that could not be read

    private final class SwitchingTokenStore: TokenStore, @unchecked Sendable {
        var answer = TokenLookup.locked
        func load() -> String? { if case .token(let token) = lookup() { token } else { nil } }
        func lookup() -> TokenLookup { answer }
        func save(_ token: String) { answer = .token(token) }
        func clear() { answer = .missing }
    }

    /// A retry that cannot read the token either clears nothing and leaves the retry working.
    func testARetryThatFailsTooKeepsEverything() async {
        _ = await usedOnline()
        let (app, unlock) = lockedLaunch()
        queue.enqueue([
            ListenEvent(id: UUID(), episodeID: 5, chapter: 1, kind: .start, positionMs: 0, occurredAt: Date())
        ])
        for _ in 0..<2 {
            await app.auth.start()
            XCTAssertEqual(app.auth.state, .checking)
            XCTAssertNotNil(app.auth.loadError, "RootView shows the retry")
            XCTAssertTrue(app.saved.isOnPhone(5))
            XCTAssertEqual(queue.pending.count, 1)
        }
        unlock()
        await app.auth.start()
        XCTAssertEqual(app.auth.state, .signedIn(sampleMe))
        XCTAssertNil(app.auth.loadError)
    }

    /// Unlocking and coming to the front arrive together.
    func testBothNoticesTogetherSignInAndClearNothing() async {
        _ = await usedOnline()
        let center = NotificationCenter()
        let store = SwitchingTokenStore()
        let made = launch()
        let auth = AuthModel(api: api, tokens: store, saved: made.saved, center: center)
        auth.onSessionEnd = { XCTFail("the login ended") }
        await auth.start()
        store.answer = .token("t")
        center.post(name: UIApplication.protectedDataDidBecomeAvailableNotification, object: nil)
        let first = auth.recovery
        center.post(name: UIApplication.didBecomeActiveNotification, object: nil)
        await first?.value
        await auth.recovery?.value
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
        XCTAssertNil(auth.loadError)
        XCTAssertTrue(made.saved.isOnPhone(5))
    }

    // MARK: a block sends one start, for its story

    func testTwoBlocksTappedDuringTheLoadSendOneStartForTheLast() async {
        let app = launch()
        let hold = Hold()
        api.episodeHook = { _ in await hold.wait() }
        let first = app.services.open(episodeID: 5, atStory: 101)
        await hold.arrived()
        await app.services.open(episodeID: 5, atStory: 102).value
        hold.release()
        await first.value
        XCTAssertEqual(events, ["start 2"])
        XCTAssertEqual(players.count, 1)
    }

    func testABlockAfterAFailedFirstLoadSendsOneStart() async {
        let app = launch()
        api.episodeResults = [5: .failure(APIError.transport)]
        await app.services.open(episodeID: 5).value
        XCTAssertEqual(events, [])
        api.episodeResults = [5: .success(sampleDetail())]
        await app.services.open(episodeID: 5, atStory: 101).value
        XCTAssertEqual(events, ["start 1"])
    }

    /// The stream failed and playback stopped: the block loads again, and starts only its story.
    func testABlockAfterTheStreamFailedSendsOneStartForItsStory() async {
        let app = launch()
        await app.services.open(episodeID: 5).value
        players[0].onFailed?()
        XCTAssertEqual(events, ["start 0", "stop 0"])
        await app.services.open(episodeID: 5, atStory: 102).value
        XCTAssertEqual(app.services.current?.currentChapter, 2)
        XCTAssertEqual(app.services.current?.isPlaying, true)
        XCTAssertEqual(events, ["start 0", "stop 0", "start 2"])
    }
}

/// `HeadingText` drawn alone, in odd widths and at the largest text.
@MainActor
final class TesterB50HeadingTests: XCTestCase {
    private static let margin = 80

    private struct Drawing {
        let height: CGFloat  // of the heading, without the margin
        let ink: Int  // the sum of every pixel's darkness
        let outside: Int  // pixels drawn on more than 2 points outside the heading's frame
        let right: Int  // the right-most drawn column, from the frame's left edge
    }

    private func draw(
        _ text: String, width: CGFloat, type: DynamicTypeSize = .large,
        alignment: Alignment = .leading, direction: LayoutDirection = .leftToRight
    ) throws -> Drawing {
        let margin = Self.margin
        let renderer = ImageRenderer(
            content: HeadingText(text: text)
                .foregroundStyle(.black)
                .frame(width: width, alignment: alignment)
                .padding(CGFloat(margin))
                .background(.white)
                .environment(\.layoutDirection, direction)
                .dynamicTypeSize(type))
        renderer.scale = 1
        let image = try XCTUnwrap(renderer.cgImage)
        let (w, h) = (image.width, image.height)
        var pixels = [UInt8](repeating: 255, count: w * h)
        let context = try XCTUnwrap(
            CGContext(
                data: &pixels, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w,
                space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue))
        context.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
        context.flush()
        var (ink, outside, right) = (0, 0, 0)
        for y in 0..<h {
            for x in 0..<w {
                let dark = 255 - Int(pixels[y * w + x])
                guard dark > 40 else { continue }
                ink += dark
                right = max(right, x - margin)
                if x < margin - 2 || x >= w - margin + 2 || y < margin - 2 || y >= h - margin + 2 { outside += 1 }
            }
        }
        return Drawing(height: CGFloat(h - 2 * margin), ink: ink, outside: outside, right: right)
    }

    /// Every glyph is drawn, inside the frame, however the words break.
    private func check(
        _ text: String, width: CGFloat, type: DynamicTypeSize, direction: LayoutDirection = .leftToRight
    ) throws {
        let note = "\(text), \(width) wide, \(type), \(direction)"
        let whole = try draw(text, width: 4000, type: type)
        let broken = try draw(text, width: width, type: type, direction: direction)
        XCTAssertGreaterThan(whole.ink, 0, note)
        XCTAssertEqual(broken.outside, 0, note)
        XCTAssertGreaterThan(broken.height, whole.height, note)
        XCTAssertEqual(Double(broken.ink), Double(whole.ink), accuracy: Double(whole.ink) * 0.06, note)
    }

    func testNothingIsCutOffHoweverTheHeadingBreaks() throws {
        for type in [DynamicTypeSize.large, .accessibility2, .accessibility5] {
            try check("Making your first episode", width: 335, type: type)
            try check("Making your first episode", width: 215, type: type)
        }
    }

    func testALongUnbrokenWordWrapsInsideTheFrame() throws {
        for type in [DynamicTypeSize.large, .accessibility2] {
            try check("Donaudampfschifffahrtsgesellschaft", width: 335, type: type)
            try check("The Donaudampfschifffahrtsgesellschaft episode", width: 335, type: type)
        }
    }

    func testRightAlignedAndRightToLeft() throws {
        let leading = try draw("Earlier", width: 335)
        let trailing = try draw("Earlier", width: 335, alignment: .trailing)
        XCTAssertLessThan(leading.right, 300)
        XCTAssertGreaterThan(trailing.right, 325)
        XCTAssertEqual(trailing.outside, 0)
        try check("Making your first episode", width: 215, type: .large, direction: .rightToLeft)
    }

    func testTheLinesAreAsCloseAsTheDrawings() throws {
        let one = try draw("Making", width: 335)
        let two = try draw("Making your first episode", width: 335)
        XCTAssertEqual(two.height - one.height, 42 * 1.05, accuracy: 1.5)
    }
}

#if DEBUG
/// The app's own screens on sample data, in a window the size of an iPhone SE.
@MainActor
final class TesterB50ScreenTests: XCTestCase {
    private static let size = CGSize(width: 375, height: 667)

    override func setUp() async throws { try setAutomation(true) }
    override func tearDown() async throws { try setAutomation(false) }

    /// As in TesterB49Tests: SwiftUI builds its accessibility tree only for an assistive client.
    private func setAutomation(_ on: Bool) throws {
        let library = try XCTUnwrap(
            dlopen((ProcessInfo.processInfo.environment["IPHONE_SIMULATOR_ROOT"] ?? "") + "/usr/lib/libAccessibility.dylib", RTLD_NOW))
        let symbol = try XCTUnwrap(dlsym(library, "_AXSSetAutomationEnabled"))
        unsafeBitCast(symbol, to: (@convention(c) (Int32) -> Void).self)(on ? 1 : 0)
    }

    private func elements(_ root: NSObject, depth: Int = 0) -> [NSObject] {
        guard depth < 60 else { return [] }
        var children = (root.accessibilityElements ?? []).compactMap { $0 as? NSObject }
        if children.isEmpty {
            let count = root.accessibilityElementCount()
            if count != NSNotFound, count > 0 {
                children = (0..<count).compactMap { root.accessibilityElement(at: $0) as? NSObject }
            }
        }
        if let view = root as? UIView { children += view.subviews.filter { !$0.isHidden } }
        return [root] + children.flatMap { elements($0, depth: depth + 1) }
    }

    @MainActor
    private struct Screen {
        let window: UIWindow
        let app: SampleApp
        let read: () -> [NSObject]

        var root: UIView { window.rootViewController!.view }
        func labelled(_ label: String) -> NSObject? {
            read().first { $0.accessibilityLabel == label && $0.isAccessibilityElement }
        }
        /// The page's own scroll view: the tallest content among the visible ones.
        var scroll: UIScrollView? {
            read().compactMap { $0 as? UIScrollView }
                .filter { $0.window != nil && $0.bounds.width > 300 && !($0 is UICollectionView) }
                .max { $0.contentSize.height < $1.contentSize.height }
        }
    }

    private func show(_ scenario: String, _ screen: String = "today", largest: Bool) async throws -> Screen {
        let request = try XCTUnwrap(SampleRequest.parse(["app", "-sample", scenario, "-screen", screen]))
        let app = SampleApp(request: request)
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(origin: .zero, size: Self.size)
        let host = UIHostingController(rootView: SampleRootView(sample: app))
        host.traitOverrides.preferredContentSizeCategory =
            largest ? .accessibilityExtraExtraExtraLarge : .large
        window.rootViewController = host
        window.makeKeyAndVisible()
        addTeardownBlock { @MainActor in window.isHidden = true }
        try await Task.sleep(for: .milliseconds(1200))
        return Screen(window: window, app: app, read: { [unowned self] in self.elements(host.view) })
    }

    /// Scrolls until the element is on screen, as a finger would, and returns its frame there.
    private func reach(_ label: String, in screen: Screen, _ note: String) async throws -> CGRect {
        let scroll = try XCTUnwrap(screen.scroll, note)
        let view = scroll.convert(scroll.bounds, to: nil)
        let bottom = max(0, scroll.contentSize.height + scroll.adjustedContentInset.bottom - scroll.bounds.height)
        var offset = -scroll.adjustedContentInset.top
        while true {
            scroll.setContentOffset(CGPoint(x: 0, y: offset), animated: false)
            try await Task.sleep(for: .milliseconds(150))
            if let element = screen.labelled(label) {
                let frame = element.accessibilityFrame
                if frame.minY >= view.minY - 1, frame.maxY <= view.maxY + 1 { return frame }
            }
            if offset >= bottom { break }
            offset = min(offset + 80, bottom)
        }
        XCTFail("\(note): \(label) is never wholly on screen; there: \(screen.read().compactMap(\.accessibilityLabel))")
        return .zero
    }

    func testAtTheLargestTextOnTheSEEveryButtonCanBeReached() async throws {
        let needed: [(String, String, [String])] = [
            ("ready", "today", ["Play Tuesday’s episode"]),
            ("no-sections", "today", ["Play Tuesday’s episode"]),
            ("making", "today", ["Change your mix while you wait"]),
            ("offline", "today", ["Try again", "Play Monday’s"]),
            ("offline-empty", "today", ["Try again"]),
            ("missed", "today", ["Play Monday’s"]),
            ("ready", "earlier", ["Friday, December 25, 6 minutes"]),
        ]
        for (scenario, name, labels) in needed {
            let screen = try await show(scenario, name, largest: true)
            for label in labels {
                let frame = try await reach(label, in: screen, "\(scenario):\(name)")
                XCTAssertGreaterThanOrEqual(frame.height, 44, "\(scenario) \(label)")
                XCTAssertGreaterThanOrEqual(frame.width, 44, "\(scenario) \(label)")
                XCTAssertGreaterThanOrEqual(frame.minX, 0, "\(scenario) \(label)")
                XCTAssertLessThanOrEqual(frame.maxX, Self.size.width, "\(scenario) \(label)")
            }
            screen.window.isHidden = true
        }
    }

    func testAtTheLargestTextEveryStateScrollsPastWhatDoesNotFit() async throws {
        for scenario in ["ready", "making", "offline", "missed", "no-sections"] {
            let screen = try await show(scenario, largest: true)
            let scroll = try XCTUnwrap(screen.scroll, scenario)
            XCTAssertGreaterThan(scroll.contentSize.height, scroll.bounds.height, scenario)
            XCTAssertTrue(scroll.isScrollEnabled, scenario)
            XCTAssertLessThanOrEqual(scroll.contentSize.width, Self.size.width, scenario)
            screen.window.isHidden = true
        }
    }

    func testVoiceOverFindsHeadingsAndNotTheStrips() async throws {
        let expected: [(String, String, [String])] = [
            ("ready", "today", ["Tuesday’s episode"]),
            ("making", "today", ["Making your first episode"]),
            ("offline", "today", ["You’re offline", "Monday’s episode"]),
            ("missed", "today", ["No episode today", "Monday’s episode"]),
            ("ready", "earlier", ["Earlier", "This week", "Last week"]),
        ]
        for (scenario, name, headings) in expected {
            let note = "\(scenario):\(name)"
            let screen = try await show(scenario, name, largest: false)
            let found = screen.read().filter(\.isAccessibilityElement)
            for heading in headings {
                let element = try XCTUnwrap(
                    found.first { $0.accessibilityLabel == heading },
                    "\(note) \(heading) in \(found.compactMap(\.accessibilityLabel))")
                XCTAssertTrue(element.accessibilityTraits.contains(.header), "\(note) \(heading)")
            }
            // The heading is laid out word by word; no word is an element of its own.
            let words = Set(headings.flatMap { $0.split(separator: " ").map(String.init) }).subtracting(headings)
            XCTAssertEqual(found.compactMap(\.accessibilityLabel).filter(words.contains), [], note)
            // A strip would show up as an element with nothing to say.
            let silent = found.filter { ($0.accessibilityLabel ?? "").isEmpty && !($0 is UIScrollView) }
            XCTAssertEqual(silent.map { "\($0)" }, [], note)
            screen.window.isHidden = true
        }
    }

    func testEveryButtonIsAtLeast44PointsAndABlockOpensItsStory() async throws {
        for (scenario, name) in [("ready", "today"), ("making", "today"), ("offline", "today"), ("ready", "earlier")] {
            let screen = try await show(scenario, name, largest: false)
            let buttons = screen.read().filter {
                $0.isAccessibilityElement && $0.accessibilityTraits.contains(.button)
            }
            XCTAssertGreaterThan(buttons.count, 3, "\(scenario):\(name)")
            for button in buttons {
                let label = "\(scenario):\(name) \(button.accessibilityLabel ?? "?")"
                XCTAssertGreaterThanOrEqual(button.accessibilityFrame.height, 43.99, label)
                XCTAssertGreaterThanOrEqual(button.accessibilityFrame.width, 43.99, label)
            }
            if scenario == "ready", name == "today" {
                let block = try XCTUnwrap(
                    screen.labelled("Bakeries pool their flour orders, Business, 1 minute 14 seconds"))
                XCTAssertTrue(block.accessibilityActivate())
                try await Task.sleep(for: .milliseconds(500))
                XCTAssertEqual(screen.app.services.current?.currentChapter, 2)
                XCTAssertTrue(screen.app.services.isNowPlayingShown)
            }
            screen.window.isHidden = true
        }
    }
}
#endif
