// EAR-B49, tester: exact events at the end, recovery edge cases, sign-out during a load, the real
// audio engine's load-then-seek, and what VoiceOver is given.
import AVFoundation
import SwiftUI
import XCTest
@testable import Earbrief

@MainActor
final class TesterB49Tests: XCTestCase {
    private var dir: URL!
    private var api: FakeAPI!
    private var queue: ListenQueue!
    private var ports: ShellPorts!
    private var services: PlayerServices!

    override func setUp() async throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        api = FakeAPI()
        api.episodeResult = .success(sampleDetail())
        api.listenResults = [.failure(APIError.transport)]
        queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        ports = ShellPorts()
        services = ports.services(api: api, queue: queue, directory: dir)
    }

    override func tearDown() async throws { try? FileManager.default.removeItem(at: dir) }

    private var events: [String] { queue.pending.map { "\($0.kind.rawValue) \($0.chapter)" } }

    /// Holds the next load of any episode until `release` is called.
    private func holdLoads() -> (arrived: () async -> Void, release: () -> Void) {
        let (arrivals, arrival) = AsyncStream.makeStream(of: Void.self)
        let (gate, opener) = AsyncStream.makeStream(of: Void.self)
        api.episodeHook = { _ in
            arrival.yield()
            for await _ in gate { return }
        }
        return ({ for await _ in arrivals { return } }, { opener.finish() })
    }

    // MARK: events

    func testReachingTheEndAndPlayingAgainSendsExactlyThese() async throws {
        await services.open(episodeID: 5).value
        let model = try XCTUnwrap(services.current)
        services.isNowPlayingShown = false
        for second in 1...30 { model.timeUpdated(Double(second)) }
        ports.players[0].onEnded?()
        let played = ["start 0", "complete 0", "start 1", "complete 1", "start 2", "complete 2"]
        XCTAssertEqual(events, played)
        XCTAssertTrue(services.current === model)
        model.togglePlay()
        XCTAssertEqual(events, played + ["start 0"])
        XCTAssertEqual(queue.pending.last?.positionMs, 0)
        XCTAssertEqual(model.position, 0)
        XCTAssertTrue(model.isPlaying)
    }

    // MARK: recovery

    func testAStreamThatFailsWhilePausedAndFailsAgainRecoversEachTimeAtTheSpeedChosen() async throws {
        await services.open(episodeID: 5).value
        let model = try XCTUnwrap(services.current)
        model.setRate(1.5)
        model.timeUpdated(1)
        model.pause()
        ports.players[0].onFailed?()
        XCTAssertEqual(events, ["start 0", "stop 0"], "a failure while paused sends nothing more")
        model.seek(to: 12)
        for round in 1...2 {
            let before = ports.players[0].calls.count
            model.play()
            await model.reloading?.value
            XCTAssertEqual(Array(ports.players[0].calls.dropFirst(before)), ["rate 1.5", "seek 12.0", "play"])
            XCTAssertEqual(api.episodeCalls.count, 1 + round)
            XCTAssertTrue(model.isPlaying)
            if round == 1 { ports.players[0].onFailed?() }
        }
        XCTAssertEqual(events, ["start 0", "stop 0", "start 1", "stop 1", "start 1"])
    }

    // MARK: the session ends during a load (EI-4)

    func testSigningOutDuringTheFirstLoadPlaysNothing() async {
        let loads = holdLoads()
        let load = services.open(episodeID: 5)
        await loads.arrived()
        services.clearLocalData()
        loads.release()
        await load.value
        XCTAssertNil(services.current)
        XCTAssertFalse(services.isNowPlayingShown)
        XCTAssertEqual(ports.players[0].loaded, [])
        XCTAssertFalse(ports.players[0].calls.contains("play"))
        XCTAssertNil(ports.remotes[0].handler)
        XCTAssertEqual(ports.nowPlaying[0].shown, [])
        XCTAssertEqual(queue.pending, [])
    }

    func testSigningOutDuringAReloadPlaysNothing() async throws {
        await services.open(episodeID: 5).value
        let model = try XCTUnwrap(services.current)
        ports.players[0].onFailed?()
        let loads = holdLoads()
        model.play()
        let reload = model.reloading
        await loads.arrived()
        services.clearLocalData()
        let calls = ports.players[0].calls
        loads.release()
        await reload?.value
        XCTAssertEqual(ports.players[0].loaded.count, 1)
        XCTAssertEqual(ports.players[0].calls, calls)
        XCTAssertNil(ports.remotes[0].handler)
        XCTAssertEqual(queue.pending, [])
    }

    // MARK: the real engine

    /// The reload loads a new item, seeks and plays at once, before the item is ready. The real
    /// adapter must carry on from there and not from the top.
    func testTheRealEngineHonoursASeekMadeRightAfterLoading() async throws {
        let file = dir.appendingPathComponent("tone.caf")
        let format = try XCTUnwrap(AVAudioFormat(standardFormatWithSampleRate: 8000, channels: 1))
        let buffer = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 8000 * 30))
        buffer.frameLength = 8000 * 30
        do {
            let out = try AVAudioFile(forWriting: file, settings: format.settings)
            try out.write(from: buffer)
        }
        let engine = AVPlayerAdapter()
        var times: [Double] = []
        var failed = false
        engine.onTime = { times.append($0) }
        engine.onFailed = { failed = true }
        for target in [0.0, 12.0] {  // a first load, then the reload
            times = []
            engine.load(file)
            engine.setRate(1)
            if target > 0 { engine.seek(to: target) }
            engine.play()
            let deadline = Date().addingTimeInterval(10)
            while (times.last ?? 0) < target + 0.6, Date() < deadline { try await Task.sleep(for: .milliseconds(100)) }
            XCTAssertGreaterThan(times.last ?? -1, target, "times: \(times)")
            XCTAssertLessThan(times.last ?? 99, target + 5, "times: \(times)")
            XCTAssertEqual(times.filter { $0 < target - 0.5 }, [], "no update from before the seek")
        }
        engine.stop()
        XCTAssertFalse(failed)
    }

    // MARK: VoiceOver

    /// Every accessibility element under a root, containers included.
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

    private func hosted(_ view: some View, size: CGSize) async throws -> (UIWindow, [NSObject]) {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(origin: .zero, size: size)
        window.rootViewController = UIHostingController(rootView: view)
        window.makeKeyAndVisible()
        try await Task.sleep(for: .milliseconds(500))
        return (window, elements(window.rootViewController!.view))
    }

    /// SwiftUI builds its accessibility tree only for an assistive client. This is the switch UI
    /// automation uses, in the simulator's own library; it is put back afterwards.
    private func setAutomation(_ on: Bool) throws {
        let library = try XCTUnwrap(
            dlopen((ProcessInfo.processInfo.environment["IPHONE_SIMULATOR_ROOT"] ?? "") + "/usr/lib/libAccessibility.dylib", RTLD_NOW))
        let symbol = try XCTUnwrap(dlsym(library, "_AXSSetAutomationEnabled"))
        unsafeBitCast(symbol, to: (@convention(c) (Int32) -> Void).self)(on ? 1 : 0)
    }

    func testVoiceOverIsGivenTheTabsAndTheMiniPlayer() async throws {
        try setAutomation(true)
        defer { try? setAutomation(false) }
        let state = MiniPlayerState(title: "Harbour", sectionKey: "world", isPlaying: true)
        let (window, found) = try await hosted(
            VStack(spacing: 0) {
                MiniPlayer(state: state, open: {}, toggle: {})
                AppTabBar(selection: .constant(.earlier))
            }, size: CGSize(width: 375, height: 300))
        defer { window.isHidden = true }
        func element(_ label: String) throws -> NSObject {
            try XCTUnwrap(
                found.first { $0.accessibilityLabel == label && $0.accessibilityTraits.contains(.button) },
                "\(label) in \(found.compactMap(\.accessibilityLabel))")
        }
        for tab in AppTab.allCases {
            let item = try element(tab.title)
            XCTAssertEqual(item.accessibilityTraits.contains(.selected), tab == .earlier, tab.title)
            XCTAssertGreaterThanOrEqual(item.accessibilityFrame.height, 44, tab.title)
            XCTAssertGreaterThanOrEqual(item.accessibilityFrame.width, 44, tab.title)
        }
        XCTAssertTrue(found.contains { $0.accessibilityTraits.contains(.tabBar) }, "the bar is a tab bar")
        for label in ["Now playing: Harbour", "Pause"] {
            let item = try element(label)
            XCTAssertGreaterThanOrEqual(item.accessibilityFrame.height, 44, label)
            XCTAssertGreaterThanOrEqual(item.accessibilityFrame.width, 44, label)
        }
    }
}
