// Tester's additions for EAR-B51: the real buttons of Now playing pressed on the hosted view, the
// messages in view at the largest text on a small phone, the sheet's story staying put, and the
// scrubber's maths over many shapes of episode.
import SwiftUI
import XCTest
@testable import Earbrief

private func chapter(_ id: Int?, _ title: String, _ start: Double, _ end: Double) -> Segment {
    Segment(
        segmentID: id, title: title, start: start, end: end, rating: nil, source: nil,
        why: id == nil ? nil : SegmentWhy(
            outlets: [WhyOutlet(name: "Example Courier", url: "https://example.com/a")],
            independentSources: 1, exploration: false, reasons: ["You follow this."], recorded: true),
        section: id == nil ? nil : SectionTag(key: "world", label: "World"))
}

private let chapters = [
    chapter(nil, "Good morning", 0, 10),
    chapter(101, "First story", 10, 40),
    chapter(102, "Second story", 45, 105),
    chapter(nil, "Traffic and weather", 105, 125),
    chapter(103, "Third story", 125, 185),
    chapter(nil, "Goodbye", 185, 200),
]

private let episode = EpisodeDetail(
    id: 7, date: "2026-12-24", title: "Episode title", durationSeconds: 200,
    audioURL: "https://example.test/audio/7.mp3", chaptersURL: "https://example.test/c.json",
    segments: chapters)

final class TesterB51RulesTests: XCTestCase {
    func testWidthsFillTheBarAndKeepTheMinimumForManyShapes() {
        let shapes: [[Double]] = [
            [60], [1, 1, 1], [1, 2, 300], [5, 400, 5, 400, 5], [0, 10, 20], [30, 31, 32, 33, 34, 35, 36],
            [2, 25, 30, 35, 400, 3, 90, 12], Array(repeating: 40, count: 12), Array(repeating: 40, count: 13),
            (1...30).map(Double.init),
        ]
        for lengths in shapes {
            for total in [320.0, 335, 350, 400] {
                let widths = ScrubberLayout.widths(lengths: lengths, total: total)
                let gaps = 3 * Double(lengths.count - 1)
                XCTAssertEqual(widths.reduce(0, +) + gaps, total, accuracy: 0.001, "\(lengths) in \(total)")
                if 24 * Double(lengths.count) + gaps <= total {
                    XCTAssertGreaterThanOrEqual(widths.min()!, 24 - 0.001, "\(lengths) in \(total)")
                }
                for (a, b) in zip(lengths.indices, lengths.indices.dropFirst()) where lengths[a] < lengths[b] {
                    XCTAssertLessThanOrEqual(widths[a], widths[b] + 0.001, "a longer story is no narrower")
                }
            }
        }
    }

    func testAPointMovesOnlyForwardAcrossTheBarWithCrowdedBlocks() {
        let many = [chapter(nil, "Hello", 0, 5)]
            + (0..<20).map { chapter($0 + 1, "S\($0)", 5 + Double($0) * 20, 25 + Double($0) * 20) }
        for segments in [chapters, many] {
            let end = segments.last!.end
            let layout = ScrubberLayout(
                segments: segments, listed: PlayingScreen.listed(segments), duration: end, width: 335)
            var last = 0.0
            for x in stride(from: 0.0, through: 335, by: 0.5) {
                let position = layout.position(atX: x)
                XCTAssertGreaterThanOrEqual(position, last)
                last = position
            }
            XCTAssertEqual(last, end, accuracy: 0.001)
            for position in stride(from: 0.0, through: end, by: 1) {
                XCTAssertEqual(layout.position(atX: layout.x(of: position)), position, accuracy: 0.001)
            }
        }
    }

    func testARecordedStoryWithNoReasonsSaysNothingAboutWhy() {
        let content = WhyContent(SegmentWhy(
            outlets: [WhyOutlet(name: "A", url: nil)], independentSources: 1, exploration: false,
            reasons: [], recorded: true))
        XCTAssertNil(content.paragraph)
        XCTAssertNil(content.notRecorded)
        XCTAssertEqual(content.outletsHeading, "Reported by one outlet")
    }
}

@MainActor
final class TesterB51ScreenTests: XCTestCase {
    private var dir: URL!
    private var windows: [UIWindow] = []

    override func setUp() async throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try setAutomation(true)
    }

    override func tearDown() async throws {
        windows.forEach { $0.isHidden = true }
        windows = []
        try setAutomation(false)
        try? FileManager.default.removeItem(at: dir)
    }

    private func opened(downloads: DownloadStore? = nil) async -> PlayerModelTests.Rig {
        let helper = PlayerModelTests()
        helper.dir = dir
        let rig = helper.rig(detail: episode, downloads: downloads)
        await rig.model.open()
        return rig
    }

    func testPressingTheRealButtonsRatesTheStoryShown() async throws {
        let r = await opened()
        r.model.jump(toChapter: 2)
        var found = try await hosted(PlayerView(model: r.model))
        XCTAssertTrue(try element("Less like this", in: found).accessibilityActivate())
        try await settle()
        XCTAssertEqual(r.api.rateSent.map(\.segmentID), [102])
        XCTAssertEqual(r.model.rating(ofChapter: 2), -1)
        found = elements(windows.last!.rootViewController!.view)
        XCTAssertTrue(try element("Less like this", in: found).accessibilityTraits.contains(.selected))
        // The chosen one again sends nothing.
        XCTAssertTrue(try element("Less like this", in: found).accessibilityActivate())
        try await settle()
        XCTAssertEqual(r.api.rateSent.count, 1)
    }

    func testPressingARealBlockSeeksToItsStart() async throws {
        let r = await opened()
        let found = try await hosted(PlayerView(model: r.model))
        XCTAssertTrue(try element("Skip to: Third story", in: found).accessibilityActivate())
        try await settle()
        XCTAssertEqual(r.model.position, 125)
        XCTAssertEqual(r.player.calls.filter { $0.hasPrefix("seek") }, ["seek 125.0"])
        let after = elements(windows.last!.rootViewController!.view)
        XCTAssertTrue(try element("Skip to: Third story", in: after).accessibilityTraits.contains(.selected))
        XCTAssertNoThrow(try element("Third story", in: after))
    }

    func testTheSheetStaysOnItsStoryAndPlaybackGoesOn() async throws {
        let r = await opened()
        r.model.jump(toChapter: 1)
        let found = try await hosted(PlayerView(model: r.model))
        XCTAssertTrue(try element("Sources and why you got this", in: found).accessibilityActivate())
        try await settle()
        XCTAssertEqual(r.model.sourcesStory?.segmentID, 101)
        XCTAssertTrue(r.model.isPlaying)
        r.model.seek(to: 130)
        try await settle()
        XCTAssertEqual(r.model.sourcesStory?.segmentID, 101)
        XCTAssertTrue(r.model.isPlaying)
    }

    /// A refused rating's sentence sits between the story and the scrubber, and pushes nothing off.
    func testARatingMessageIsInViewAtTheLargestTextOnASmallPhone() async throws {
        let r = await opened()
        r.api.rateResult = .failure(APIError.transport)
        await r.model.rate(chapter: 1, value: 1)
        let sentence = AuthModel.sentence(for: APIError.transport)
        let found = try await hosted(
            PlayerView(model: r.model).environment(\.dynamicTypeSize, .accessibility5), size: Self.small)
        for label in [sentence, "Skip to: First story", "Previous story", "Pause", "Next story", "Save to this phone"] {
            try assertInView(label, found, Self.small)
        }
        let message = try element(sentence, in: found).accessibilityFrame
        XCTAssertLessThanOrEqual(
            message.maxY, try element("Skip to: First story", in: found).accessibilityFrame.minY + 1)
        XCTAssertLessThan(try element("First story", in: found).accessibilityFrame.minY, message.minY)
    }

    /// The failed download's sentence is the tallest the bottom row gets.
    func testAFailedDownloadIsInViewAndClearOfTheTransportAtTheLargestTextOnASmallPhone() async throws {
        let store = DownloadStore(directory: dir.appendingPathComponent("Episodes"), session: StubProtocol.session())
        let r = await opened(downloads: store)
        StubProtocol.install { _ in .init(status: 500) }
        await r.model.download()
        let found = try await hosted(
            PlayerView(model: r.model).environment(\.dynamicTypeSize, .accessibility5), size: Self.small)
        for label in ["Pause", "Next story", DownloadStore.failedSentence, "Try again"] {
            try assertInView(label, found, Self.small)
        }
        let sentence = try element(DownloadStore.failedSentence, in: found).accessibilityFrame
        let pause = try element("Pause", in: found).accessibilityFrame
        XCTAssertGreaterThanOrEqual(sentence.minY, pause.maxY, "the sentence is under the transport, not over it")
    }

    /// Round 2: the bottom takes its height first, which must still leave the title room to scroll in.
    func testTheTitleKeepsRoomToScrollUnderEachSentenceAtTheLargestTextOnASmallPhone() async throws {
        for (download, rating) in [(false, false), (true, false), (false, true), (true, true)] {
            let store = DownloadStore(
                directory: dir.appendingPathComponent(UUID().uuidString), session: StubProtocol.session())
            let r = await opened(downloads: store)
            if download {
                StubProtocol.install { _ in .init(status: 500) }
                await r.model.download()
            }
            if rating {
                r.api.rateResult = .failure(APIError.transport)
                await r.model.rate(chapter: 1, value: 1)
            }
            _ = try await hosted(
                PlayerView(model: r.model).environment(\.dynamicTypeSize, .accessibility5), size: Self.small)
            let scroll = try XCTUnwrap(scrollViews(windows.last!.rootViewController!.view).first)
            let state = "download failed \(download), rating failed \(rating): \(scroll.bounds.height) points"
            // One line of the title at the size it stops growing at is about 60 points.
            XCTAssertGreaterThanOrEqual(scroll.bounds.height, 60, state)
        }
    }

    /// The whole cover, bar included: read from the top down, with whole targets.
    func testTheCoverReadsInOrderWithWholeTargets() async throws {
        let api = FakeAPI()
        api.episodeResult = .success(episode)
        let services = PlayerServices(
            api: api, queue: ListenQueue(api: api, fileURL: dir.appendingPathComponent("queue.json")),
            downloads: DownloadStore(directory: dir.appendingPathComponent("audio")), reachability: nil,
            now: { Date(timeIntervalSince1970: 1_798_552_800) },
            makeAudioPlayer: { FakeAudioPlayer() }, makeNowPlaying: { FakeNowPlaying() },
            makeRemote: { FakeRemote() })
        await services.open(episodeID: 7).value
        for size in [CGSize(width: 390, height: 844), CGSize(width: 375, height: 667)] {
            let found = try await hosted(NowPlayingCover(services: services, timeZone: "America/New_York"), size: size)
            let order = ["Close", "Thursday’s episode", "Playback speed, 1 times", "First story",
                         "Sources and why you got this", "More like this", "Less like this", "Skip to: First story",
                         "Previous story", "Back 15 seconds", "Pause", "Forward 30 seconds", "Next story",
                         "Save to this phone"]
            let frames = try order.map { try element($0, in: found).accessibilityFrame }
            for (label, frame) in zip(order, frames) {
                XCTAssertTrue(CGRect(origin: .zero, size: size).contains(frame), "\(label) at \(frame) in \(size)")
                guard label != "Thursday’s episode", label != "First story" else { continue }
                XCTAssertGreaterThanOrEqual(frame.height, 44, label)
                if !label.hasPrefix("Skip to") { XCTAssertGreaterThanOrEqual(frame.width, 44, label) }
            }
            // The order the bar and the story each list their elements in; the bar is a view of its own.
            let labels = found.map(\.accessibilityLabel)
            for part in [Array(order[..<3]), Array(order[3...])] {
                let places = try part.map { try XCTUnwrap(labels.firstIndex(of: $0), $0) }
                XCTAssertEqual(places, places.sorted(), "\(part)")
            }
            // The bar is above the story, and its three do not overlap.
            XCTAssertLessThanOrEqual(frames[0].maxY, frames[3].minY)
            XCTAssertLessThanOrEqual(frames[0].maxX, frames[1].minX)
            XCTAssertLessThanOrEqual(frames[1].maxX, frames[2].minX)
        }
    }

    /// Round 3: the real sheet, dark at the largest text: down the margin the section's colour is one
    /// run from the top that ends with the header, and none is left once the header is out of view.
    func testTheRealSheetLeavesNoSectionColourOverTheTextWhenScrolled() async throws {
        let r = await opened()
        r.model.jump(toChapter: 1)
        let found = try await hosted(PlayerView(model: r.model), size: Self.small, darkAndLargest: true)
        XCTAssertTrue(try element("Sources and why you got this", in: found).accessibilityActivate())
        try await settle()
        try await settle()
        let sheet = try XCTUnwrap(windows.last?.rootViewController?.presentedViewController?.view)
        let scroll = try XCTUnwrap(scrollViews(sheet).first)
        let end = scroll.contentSize.height + scroll.adjustedContentInset.bottom - scroll.bounds.height
        XCTAssertGreaterThan(end, 300, "too short to scroll the header away")
        let first = try margin(of: sheet)
        let colour = first[30]
        let headerHeight = try XCTUnwrap(first[30...].firstIndex { $0 != colour }, "the header fills the sheet")
        for offset in [CGFloat(headerHeight / 2), end] {
            scroll.contentOffset.y = offset
            try await settle()
            XCTAssertEqual(scroll.contentOffset.y, offset, accuracy: 1)
            let column = try margin(of: sheet)
            let left = max(0, headerHeight - Int(offset))
            XCTAssertFalse(column[(left + 2)...].contains(colour), "section colour below the header at \(offset)")
            if left > 40 { XCTAssertEqual(column[30], colour, "the header's own colour at \(offset)") }
        }
    }

    /// Round 3: a reload that fails swaps the spinner for the sentence, and Play can try again.
    func testAReloadThatFailsSwapsTheSpinnerForTheSentence() async throws {
        let r = await opened()
        let (held, release) = AsyncStream.makeStream(of: Void.self)
        r.api.episodeHook = { _ in for await _ in held { break } }
        r.api.episodeResult = .failure(APIError.transport)
        r.model.playbackFailed()
        let sentence = AuthModel.sentence(for: APIError.transport)
        var found = try await hosted(PlayerView(model: r.model))
        XCTAssertNoThrow(try element(sentence, in: found))
        XCTAssertFalse(found.contains { $0.accessibilityLabel == "Loading" })
        XCTAssertTrue(try element("Play", in: found).accessibilityActivate())
        try await settle()
        found = elements(windows.last!.rootViewController!.view)
        XCTAssertNoThrow(try element("Loading", in: found))
        XCTAssertNoThrow(try element("First story", in: found), "the story stays up meanwhile")
        XCTAssertFalse(found.contains { $0.accessibilityLabel == sentence })
        release.yield()
        await r.model.reloading?.value
        try await settle()
        found = elements(windows.last!.rootViewController!.view)
        XCTAssertNoThrow(try element(sentence, in: found))
        XCTAssertFalse(found.contains { $0.accessibilityLabel == "Loading" })
        XCTAssertNoThrow(try element("Play", in: found))
    }

    // MARK: hosting

    /// The colours down a line 5 points in from the left, one a point, where there is never text.
    private func margin(of view: UIView) throws -> [[UInt8]] {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let image = UIGraphicsImageRenderer(size: view.bounds.size, format: format).image { _ in
            view.drawHierarchy(in: view.bounds, afterScreenUpdates: true)
        }
        let height = Int(view.bounds.height)
        let strip = try XCTUnwrap(image.cgImage?.cropping(to: CGRect(x: 5, y: 0, width: 1, height: height)))
        var bytes = [UInt8](repeating: 0, count: height * 4)
        let context = try XCTUnwrap(CGContext(
            data: &bytes, width: 1, height: height, bitsPerComponent: 8, bytesPerRow: 4,
            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        context.draw(strip, in: CGRect(x: 0, y: 0, width: 1, height: height))
        return (0..<height).map { Array(bytes[($0 * 4)..<($0 * 4 + 4)]) }
    }

    private func scrollViews(_ view: UIView) -> [UIScrollView] {
        ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrollViews)
    }

    /// The SE less its status and navigation bars.
    private static let small = CGSize(width: 375, height: 603)

    private func assertInView(_ label: String, _ found: [NSObject], _ size: CGSize) throws {
        let frame = try element(label, in: found).accessibilityFrame
        XCTAssertTrue(CGRect(origin: .zero, size: size).contains(frame), "\(label) at \(frame) in \(size)")
    }


    private func settle() async throws { try await Task.sleep(for: .milliseconds(700)) }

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

    private func element(_ label: String, in found: [NSObject]) throws -> NSObject {
        try XCTUnwrap(
            found.first { $0.accessibilityLabel == label },
            "\(label) in \(found.compactMap(\.accessibilityLabel))")
    }

    private func hosted(
        _ view: some View, size: CGSize = CGSize(width: 390, height: 763), darkAndLargest: Bool = false
    ) async throws -> [NSObject] {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(origin: .zero, size: size)
        let host = UIHostingController(rootView: view.background(Theme.playerBackground))
        window.rootViewController = host
        if darkAndLargest {
            // On the window, as the phone's own settings are, so that a presented sheet has them too.
            window.traitOverrides.userInterfaceStyle = .dark
            window.traitOverrides.preferredContentSizeCategory = .accessibilityExtraExtraExtraLarge
        }
        window.makeKeyAndVisible()
        windows.append(window)
        // The simulator's own notch and home bar are not part of the size asked for.
        let inset = host.view.safeAreaInsets
        host.additionalSafeAreaInsets = UIEdgeInsets(
            top: -inset.top, left: -inset.left, bottom: -inset.bottom, right: -inset.right)
        try await Task.sleep(for: .seconds(1))
        return elements(window.rootViewController!.view)
    }
}
