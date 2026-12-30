// EAR-B49: the app-wide player, the mini player's rule and the segment's section.
import SwiftUI
import XCTest
@testable import Earbrief

@MainActor
final class AppPlayerTests: XCTestCase {
    private var dir: URL!
    private var api: FakeAPI!
    private var queue: ListenQueue!
    private var ports: ShellPorts!
    private var services: PlayerServices!

    override func setUp() async throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        api = FakeAPI()
        api.episodeResults = [5: .success(sampleDetail()), 6: .success(episode(6))]
        api.listenResults = [.failure(APIError.transport)]  // the queue keeps every event
        queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        ports = ShellPorts()
        services = ports.services(api: api, queue: queue, directory: dir)
    }

    override func tearDown() async throws { try? FileManager.default.removeItem(at: dir) }

    private func episode(_ id: Int) -> EpisodeDetail {
        EpisodeDetail(
            id: id, date: "2026-12-04", title: "Thursday", durationSeconds: 30,
            audioURL: "https://example.test/audio/\(id).mp3", chaptersURL: "https://example.test/c.json",
            segments: sampleDetail().segments)
    }

    /// Every queued event, as "kind episode".
    private var events: [String] { queue.pending.map { "\($0.kind.rawValue) \($0.episodeID)" } }

    private var miniState: MiniPlayerState? {
        MiniPlayerState.make(
            detail: services.current?.detail, chapter: services.current?.currentChapter ?? 0,
            isPlaying: services.current?.isPlaying ?? false, nowPlayingShown: services.isNowPlayingShown)
    }

    func testOpenShowsNowPlayingAndStarts() async {
        await services.open(episodeID: 5).value
        XCTAssertTrue(services.isNowPlayingShown)
        XCTAssertEqual(services.current?.isPlaying, true)
        XCTAssertEqual(events, ["start 5"])
    }

    func testClosingNowPlayingSendsNothingAndPlaybackGoesOn() async {
        await services.open(episodeID: 5).value
        let calls = ports.players[0].calls
        services.isNowPlayingShown = false
        XCTAssertEqual(events, ["start 5"])
        XCTAssertEqual(ports.players[0].calls, calls)
        XCTAssertEqual(services.current?.isPlaying, true)
    }

    /// The real shell in a window: changing tab, and putting the cover up and taking it down, leave
    /// the player alone.
    func testTheHostedShellKeepsThePlayerThroughTabsAndTheCover() async throws {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let tabs = AppTabs()
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        let window = UIWindow(windowScene: scene)
        window.rootViewController = UIHostingController(
            rootView: HomeView(auth: auth, api: api, services: services, me: sampleMe, tabs: tabs))
        window.makeKeyAndVisible()
        defer { window.isHidden = true }
        func settle() async throws { try await Task.sleep(for: .milliseconds(800)) }

        try await settle()
        await services.open(episodeID: 5).value
        try await settle()
        XCTAssertNotNil(window.rootViewController?.presentedViewController, "the cover is up")
        services.isNowPlayingShown = false
        try await settle()
        XCTAssertNil(window.rootViewController?.presentedViewController, "the cover is down")
        for tab in [AppTab.earlier, .mix, .today] {
            let loads = api.episodesCalls
            tabs.selected = tab
            try await settle()
            if tab == .earlier { XCTAssertGreaterThan(api.episodesCalls, loads, "the tab really changed") }
        }
        XCTAssertEqual(events, ["start 5"])
        XCTAssertEqual(services.current?.isPlaying, true)
        XCTAssertFalse(ports.players[0].calls.contains("pause"))
        XCTAssertFalse(ports.players[0].calls.contains("stop"))
    }

    func testOpeningAnotherEpisodeStopsTheOldThenStartsTheNew() async {
        await services.open(episodeID: 5).value
        await services.open(episodeID: 6).value
        XCTAssertEqual(events, ["start 5", "stop 5", "start 6"])
    }

    func testOpeningTheCurrentEpisodeAgainKeepsItPlayingWhereItWas() async {
        await services.open(episodeID: 5).value
        let model = services.current
        model?.timeUpdated(1)
        services.isNowPlayingShown = false
        let calls = ports.players[0].calls
        await services.open(episodeID: 5).value
        XCTAssertTrue(services.current === model)
        XCTAssertTrue(services.isNowPlayingShown)
        XCTAssertEqual(model?.position, 1)
        XCTAssertEqual(model?.isPlaying, true)
        XCTAssertEqual(events, ["start 5"])
        XCTAssertEqual(ports.players[0].calls, calls)
        XCTAssertEqual(api.episodeCalls, [5])
        XCTAssertEqual(ports.players.count, 1)
    }

    func testOpeningTheCurrentEpisodeAgainLeavesItPaused() async {
        await services.open(episodeID: 5).value
        services.current?.timeUpdated(1)
        services.current?.pause()
        services.isNowPlayingShown = false
        let calls = ports.players[0].calls
        await services.open(episodeID: 5).value
        XCTAssertEqual(services.current?.position, 1)
        XCTAssertEqual(services.current?.isPlaying, false)
        XCTAssertEqual(events, ["start 5", "stop 5"])
        XCTAssertEqual(ports.players[0].calls, calls)
    }

    func testReopeningAfterAFailedLoadLoadsAgain() async {
        api.episodeResults[5] = .failure(APIError.transport)
        await services.open(episodeID: 5).value
        XCTAssertNil(services.current?.detail)
        XCTAssertNotNil(services.current?.message)
        api.episodeResults[5] = .success(sampleDetail())
        await services.open(episodeID: 5).value
        XCTAssertEqual(api.episodeCalls, [5, 5])
        XCTAssertNil(services.current?.message)
        XCTAssertEqual(services.current?.isPlaying, true)
        XCTAssertEqual(events, ["start 5"])
    }

    // MARK: a stream that fails after a good load

    private let freshURL = "https://example.test/audio/5.mp3?sig=fresh"

    /// Episode 5 playing at 2 s, then the stream fails; the next fetch gives a new signed URL.
    private func failedStream() async throws -> PlayerModel {
        await services.open(episodeID: 5).value
        let model = try XCTUnwrap(services.current)
        model.timeUpdated(1)
        model.timeUpdated(2)
        ports.players[0].onFailed?()
        api.episodeResults[5] = .success(
            EpisodeDetail(
                id: 5, date: "2026-12-05", title: "Friday", durationSeconds: 30, audioURL: freshURL,
                chaptersURL: "https://example.test/c.json", segments: sampleDetail().segments))
        return model
    }

    func testPlayAfterAFailedStreamFetchesAgainAndResumesAtTheKeptPosition() async throws {
        let model = try await failedStream()
        XCTAssertEqual(model.isPlaying, false)
        XCTAssertNotNil(model.message)
        XCTAssertEqual(events, ["start 5", "stop 5"])
        model.timeUpdated(0)
        model.timeUpdated(0)
        XCTAssertEqual(model.position, 2, "a dead item's clock is ignored")
        let before = ports.players[0].calls.count

        model.togglePlay()
        model.togglePlay()
        await model.reloading?.value
        XCTAssertEqual(api.episodeCalls, [5, 5], "one fetch for two presses")
        XCTAssertEqual(ports.players[0].loaded.last?.absoluteString, freshURL)
        XCTAssertEqual(Array(ports.players[0].calls.dropFirst(before)), ["rate 1.0", "seek 2.0", "play"])
        XCTAssertEqual(model.isPlaying, true)
        XCTAssertEqual(model.position, 2)
        XCTAssertNil(model.message)
        XCTAssertEqual(events, ["start 5", "stop 5", "start 5"])
        XCTAssertEqual(queue.pending.map(\.positionMs), [0, 2000, 2000])
    }

    func testAFailedRefetchLeavesTheSentenceAndPlayCanBeTriedAgain() async throws {
        let model = try await failedStream()
        let fresh = api.episodeResults[5]
        api.episodeResults[5] = .failure(APIError.transport)
        ports.remotes[0].send(.play)
        await model.reloading?.value
        XCTAssertEqual(model.isPlaying, false)
        XCTAssertFalse(model.isLoading)
        XCTAssertNotNil(model.message)
        XCTAssertEqual(model.position, 2)
        XCTAssertEqual(ports.players[0].loaded.count, 1)
        XCTAssertEqual(events, ["start 5", "stop 5"])

        api.episodeResults[5] = fresh
        ports.remotes[0].send(.play)
        await model.reloading?.value
        XCTAssertEqual(api.episodeCalls, [5, 5, 5])
        XCTAssertEqual(model.isPlaying, true)
        XCTAssertNil(model.message)
        XCTAssertEqual(events, ["start 5", "stop 5", "start 5"])
    }

    func testAReloadThatLandsAfterAnotherEpisodeOpenedDoesNothing() async throws {
        let model = try await failedStream()
        var release: CheckedContinuation<Void, Never>?
        let (held, holding) = AsyncStream.makeStream(of: Void.self)
        api.episodeHook = { id in
            guard id == 5 else { return }
            await withCheckedContinuation { continuation in
                release = continuation
                holding.yield()
            }
        }
        model.play()
        let reload = model.reloading
        var waiting = held.makeAsyncIterator()
        await waiting.next()
        await services.open(episodeID: 6).value
        let old = ports.players[0].calls
        let shown = ports.nowPlaying[0].shown
        release?.resume()
        await reload?.value
        XCTAssertEqual(ports.players[0].loaded.count, 1)
        XCTAssertEqual(ports.players[0].calls, old)
        XCTAssertEqual(ports.nowPlaying[0].shown, shown)
        XCTAssertNil(ports.remotes[0].handler)
        XCTAssertEqual(events, ["start 5", "stop 5", "start 6"])
    }

    /// The lock screen's pause and the headphones coming out both cancel the play that was asked.
    func testAPauseDuringTheReloadKeepsItPaused() async throws {
        for systemPause in [false, true] {
            ports = ShellPorts()
            queue.clear()
            services = ports.services(api: api, queue: queue, directory: dir)
            api.episodeHook = nil
            api.episodeResults[5] = .success(sampleDetail())
            let model = try await failedStream()
            model.play()
            if systemPause { ports.players[0].onSystemPause?(false) } else { ports.remotes[0].send(.pause) }
            await model.reloading?.value
            XCTAssertEqual(ports.players[0].loaded.count, 2)
            XCTAssertEqual(model.isPlaying, false)
            XCTAssertEqual(events, ["start 5", "stop 5"])
        }
    }

    func testReopeningTheCurrentEpisodeAfterAFailedStreamFetchesAndPlays() async throws {
        let model = try await failedStream()
        services.isNowPlayingShown = false
        await services.open(episodeID: 5).value
        XCTAssertTrue(services.current === model)
        XCTAssertEqual(api.episodeCalls, [5, 5])
        XCTAssertEqual(ports.players.count, 1)
        XCTAssertEqual(ports.players[0].loaded.last?.absoluteString, freshURL)
        XCTAssertTrue(ports.players[0].calls.contains("seek 2.0"))
        XCTAssertEqual(model.isPlaying, true)
        XCTAssertEqual(events, ["start 5", "stop 5", "start 5"])
    }

    func testADownloadedEpisodeReloadsFromItsFile() async throws {
        let audio = dir.appendingPathComponent("E")
        try FileManager.default.createDirectory(at: audio, withIntermediateDirectories: true)
        try Data("audio".utf8).write(to: audio.appendingPathComponent("5.mp3"))
        let model = try await failedStream()
        model.play()
        await model.reloading?.value
        XCTAssertEqual(ports.players[0].loaded.map(\.isFileURL), [true, true])
        XCTAssertEqual(ports.players[0].loaded.last?.lastPathComponent, "5.mp3")
        XCTAssertTrue(model.playingLocalFile)
        XCTAssertEqual(model.isPlaying, true)
    }

    func testSigningOutFromTheMiniPlayerLeavesNothing() async throws {
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        auth.onSessionEnd = { [services] in services?.clearLocalData() }
        let audio = dir.appendingPathComponent("E")
        try FileManager.default.createDirectory(at: audio, withIntermediateDirectories: true)
        try Data("audio".utf8).write(to: audio.appendingPathComponent("5.mp3"))
        await services.open(episodeID: 5).value
        services.isNowPlayingShown = false
        XCTAssertNotNil(miniState)
        await auth.signOut()
        XCTAssertNil(services.current)
        XCTAssertFalse(services.isNowPlayingShown)
        XCTAssertNil(miniState)
        XCTAssertTrue(ports.players[0].calls.contains("stop"))
        XCTAssertNil(ports.remotes[0].handler)
        XCTAssertEqual(queue.pending, [])
        XCTAssertEqual((try? FileManager.default.contentsOfDirectory(atPath: audio.path)) ?? [], [])
    }

    func testTheEndKeepsThePlayerAndPlayStartsAgain() async {
        await services.open(episodeID: 5).value
        services.isNowPlayingShown = false
        let model = services.current
        ports.players[0].onEnded?()
        XCTAssertTrue(services.current === model)
        XCTAssertEqual(model?.isPlaying, false)
        XCTAssertEqual(miniState?.buttonLabel, "Play")
        model?.togglePlay()
        XCTAssertEqual(model?.isPlaying, true)
        XCTAssertEqual(model?.position, 0)
        XCTAssertTrue(ports.players[0].calls.contains("seek 0.0"))
        XCTAssertFalse(ports.players[0].calls.contains("stop"))
    }

    func testASlowLoadOfAReplacedEpisodeDoesNothing() async {
        var release: CheckedContinuation<Void, Never>?
        let (held, holding) = AsyncStream.makeStream(of: Void.self)
        api.episodeHook = { id in
            guard id == 5 else { return }
            await withCheckedContinuation { continuation in
                release = continuation
                holding.yield()
            }
        }
        let slow = services.open(episodeID: 5)
        var waiting = held.makeAsyncIterator()
        await waiting.next()
        await services.open(episodeID: 6).value
        release?.resume()
        await slow.value
        XCTAssertEqual(services.current?.episodeID, 6)
        XCTAssertEqual(ports.players[0].loaded, [])
        XCTAssertFalse(ports.players[0].calls.contains("play"))
        XCTAssertNil(ports.remotes[0].handler)
        XCTAssertEqual(ports.nowPlaying[0].shown, [])
        XCTAssertNotNil(ports.remotes[1].handler)
        XCTAssertEqual(events, ["start 6"])
    }

    func testLockScreenCommandsReachTheCurrentPlayerOnly() async {
        await services.open(episodeID: 5).value
        services.isNowPlayingShown = false
        ports.remotes[0].send(.pause)
        XCTAssertEqual(services.current?.isPlaying, false)
        ports.remotes[0].send(.play)
        XCTAssertEqual(services.current?.isPlaying, true)

        await services.open(episodeID: 6).value
        let old = ports.players[0].calls
        ports.remotes[0].send(.play)
        XCTAssertNil(ports.remotes[0].handler)
        XCTAssertEqual(ports.players[0].calls, old)
        ports.remotes[1].send(.pause)
        XCTAssertEqual(services.current?.isPlaying, false)
        XCTAssertEqual(ports.players[1].calls.last, "pause")
    }
}

final class MiniPlayerStateTests: XCTestCase {
    private func make(detail: EpisodeDetail?, chapter: Int = 1, playing: Bool = true, shown: Bool = false)
        -> MiniPlayerState?
    {
        MiniPlayerState.make(detail: detail, chapter: chapter, isPlaying: playing, nowPlayingShown: shown)
    }

    func testHiddenWithNothingLoadedOrWhileNowPlayingIsShown() {
        XCTAssertNil(make(detail: nil))
        XCTAssertNil(make(detail: sampleDetail(), shown: true))
        XCTAssertNotNil(make(detail: sampleDetail()))
    }

    func testTitleSectionAndLabels() {
        let detail = EpisodeDetail(
            id: 1, date: "2026-12-05", title: "Friday", durationSeconds: 10, audioURL: "a", chaptersURL: "c",
            segments: [
                Segment(
                    segmentID: 1, title: "Story", start: 0, end: 10, rating: nil, source: nil,
                    section: SectionTag(key: "tech", label: "Tech"))
            ])
        let state = make(detail: detail, chapter: 0)
        XCTAssertEqual(state?.title, "Story")
        XCTAssertEqual(state?.sectionKey, "tech")
        XCTAssertEqual(state?.accessibilityLabel, "Now playing: Story")
        XCTAssertEqual(state?.buttonLabel, "Pause")
        XCTAssertEqual(make(detail: detail, chapter: 0, playing: false)?.buttonLabel, "Play")
        XCTAssertEqual(make(detail: detail, chapter: 9)?.title, "Friday")
    }

    @MainActor
    func testTabsSayTheirNameAndWhetherTheyAreSelected() {
        XCTAssertEqual(AppTab.allCases.map(\.title), ["Today", "Earlier", "Your mix"])
        XCTAssertTrue(AppTab.earlier.traits(selected: .earlier).contains(.isSelected))
        XCTAssertFalse(AppTab.earlier.traits(selected: .today).contains(.isSelected))
        XCTAssertEqual(AppTabs().selected, .today)
    }
}

final class SegmentSectionTests: XCTestCase {
    private func segment(_ extra: String) throws -> Segment {
        let json = #"{"title":"T","start_s":0,"end_s":1\#(extra)}"#
        return try JSONDecoder().decode(Segment.self, from: Data(json.utf8))
    }

    func testSectionDecodesWhenPresentNullAndMissing() throws {
        XCTAssertEqual(
            try segment(#","section":{"key":"world","label":"World"}"#).section,
            SectionTag(key: "world", label: "World"))
        XCTAssertNil(try segment(#","section":null"#).section)
        XCTAssertNil(try segment("").section)
    }
}
