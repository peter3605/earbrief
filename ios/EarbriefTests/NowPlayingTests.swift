// Now playing and the sources sheet (EAR-B51): the pure rules, what the screen asks of the model,
// and what VoiceOver finds on the hosted views.
import SwiftUI
import XCTest
@testable import Earbrief

private func why(
    _ names: [(String, String?)] = [("Example Courier", "https://example.com/a")], sources: Int = 1,
    reasons: [String] = ["You follow this."], recorded: Bool = true
) -> SegmentWhy {
    SegmentWhy(
        outlets: names.map { WhyOutlet(name: $0.0, url: $0.1) }, independentSources: sources,
        exploration: false, reasons: reasons, recorded: recorded)
}

private func chapter(_ id: Int?, _ title: String, _ start: Double, _ end: Double) -> Segment {
    Segment(
        segmentID: id, title: title, start: start, end: end, rating: nil, source: nil,
        why: id == nil ? nil : why(), section: id == nil ? nil : SectionTag(key: "world", label: "World"))
}

/// Greeting, two stories with a gap between, traffic and weather, a story, sign-off.
private let chapters = [
    chapter(nil, "Good morning", 0, 10),
    chapter(101, "First story", 10, 40),
    chapter(102, "Second story", 45, 105),
    chapter(nil, "Traffic and weather", 105, 125),
    chapter(103, "Third story", 125, 185),
    chapter(nil, "Goodbye", 185, 200),
]

private func episode(_ segments: [Segment] = chapters) -> EpisodeDetail {
    EpisodeDetail(
        id: 7, date: "2026-12-24", title: "Episode title", durationSeconds: 200,
        audioURL: "https://example.test/audio/7.mp3", chaptersURL: "https://example.test/c.json",
        segments: segments)
}

final class PlayingRulesTests: XCTestCase {
    func testListedLeavesOutTheGreetingAndTheSignOff() {
        XCTAssertEqual(PlayingScreen.listed(chapters), [1, 2, 3, 4])
        XCTAssertEqual(PlayingScreen.listed([]), [])
        XCTAssertEqual(PlayingScreen.listed([chapters[0]]), [])
        XCTAssertEqual(PlayingScreen.listed([chapters[0], chapters[5]]), [])
        // A story first or last is listed.
        XCTAssertEqual(PlayingScreen.listed([chapters[1], chapters[2]]), [0, 1])
    }

    func testShownChapter() {
        let listed = PlayingScreen.listed(chapters)
        // Greeting, stories, traffic and weather, sign-off. A gap is the chapter before's.
        XCTAssertEqual((0...5).map { PlayingScreen.shown(current: $0, listed: listed) }, [1, 1, 2, 3, 4, 4])
        XCTAssertNil(PlayingScreen.shown(current: 0, listed: []))
        let tracker = ListenTracker(
            chapters: chapters.map { ($0.start, $0.end) }, episodeID: 7, now: { Date() }, makeID: { UUID() })
        XCTAssertEqual(PlayingScreen.shown(current: tracker.chapter(at: 42), listed: listed), 1)
    }

    func testNextHasSomewhereToGoOnlyBeforeTheLastListedChapter() {
        let listed = PlayingScreen.listed(chapters)
        XCTAssertEqual((0...5).map { PlayingScreen.hasNext(current: $0, listed: listed) },
                       [true, true, true, true, false, false])
        XCTAssertFalse(PlayingScreen.hasNext(current: 0, listed: []))
    }

    func testWidthsFollowLengthKeepTheMinimumAndFillTheBar() {
        func filled(_ widths: [Double]) -> Double { widths.reduce(0, +) + 3 * Double(widths.count - 1) }
        let even = ScrubberLayout.widths(lengths: [60, 120], total: 303)
        XCTAssertEqual(even, [100, 200])
        let short = ScrubberLayout.widths(lengths: [1, 100, 200], total: 330)
        XCTAssertEqual(short[0], 24)
        XCTAssertEqual(short[2], short[1] * 2, accuracy: 0.001)
        XCTAssertEqual(filled(short), 330, accuracy: 0.001)
        // Too many to keep the minimum: by length, still the whole bar.
        let many = ScrubberLayout.widths(lengths: Array(repeating: 10, count: 20), total: 300)
        XCTAssertEqual(filled(many), 300, accuracy: 0.001)
        XCTAssertLessThan(many[0], 24)
        XCTAssertEqual(filled(ScrubberLayout.widths(lengths: [0, 0], total: 43)), 43, accuracy: 0.001)
    }

    func testAPointIsAPlaceInTheEpisodeAndBack() {
        let layout = ScrubberLayout(
            segments: chapters, listed: PlayingScreen.listed(chapters), duration: 200, width: 350)
        XCTAssertEqual(layout.spans, [0...45, 45...105, 105...125, 125...200])
        XCTAssertEqual(layout.position(atX: -5), 0)
        XCTAssertEqual(layout.position(atX: 0), 0)
        XCTAssertEqual(layout.position(atX: 350), 200, accuracy: 0.001)
        XCTAssertEqual(layout.position(atX: 900), 200)
        XCTAssertEqual(layout.x(of: 0), 0)
        XCTAssertEqual(layout.x(of: 200), 350, accuracy: 0.001)
        for position in [0.0, 1, 44, 45, 80, 105, 124, 125, 199, 200] {
            XCTAssertEqual(layout.position(atX: layout.x(of: position)), position, accuracy: 0.001)
        }
        // In the gap after the first block: the second one's start.
        XCTAssertEqual(layout.position(atX: layout.widths[0] + 1), 45)
    }

    func testWithNoChaptersThereIsOneBlockForTheEpisode() {
        let layout = ScrubberLayout(segments: [], listed: [], duration: 200, width: 300)
        XCTAssertEqual(layout.widths, [300])
        XCTAssertEqual(layout.position(atX: 150), 100)
    }

    func testWords() {
        XCTAssertEqual(PlayingScreen.savingLine(0.4), "Saving, 40%")
        XCTAssertEqual(PlayingScreen.savedAnnouncement("A story"), "Saved for A story.")
        XCTAssertEqual(PlayerView.speedLabel(1), "1×")
        XCTAssertEqual(PlayerView.speedLabel(1.25), "1.25×")
        XCTAssertEqual(PlayerView.spokenSpeed(1), "Playback speed, 1 times")
    }

    func testSheetTexts() {
        let one = WhyContent(why())
        XCTAssertEqual(one.outletsHeading, "Reported by one outlet")
        XCTAssertNil(one.backedLine)
        XCTAssertEqual(one.paragraph, "You follow this.")
        XCTAssertNil(one.notRecorded)
        XCTAssertEqual(
            one.checked,
            "Names and numbers in this story were checked against the reporting it came from before it was voiced.")
        let two = WhyContent(why([("A", nil), ("B", "ftp://example.com/b")], sources: 2,
                                 reasons: ["One.", "Two."]))
        XCTAssertEqual(two.outletsHeading, "Reported by two outlets")
        XCTAssertNil(two.backedLine)
        XCTAssertEqual(two.paragraph, "One. Two.")
        // No link, and a link that is not http: plain names.
        XCTAssertEqual(two.outlets.map(\.url), [nil, nil])
        let eleven = WhyContent(why((1...11).map { ("Outlet \($0)", nil) }, sources: 3))
        XCTAssertEqual(eleven.outletsHeading, "Reported by 11 outlets")
        XCTAssertEqual(eleven.backedLine, "Backed by 3 independent sources")
        XCTAssertEqual(WhyContent(why([("A", nil), ("B", nil)])).backedLine, "Backed by 1 source")
        XCTAssertNil(WhyContent(why([("A", nil), ("B", nil)], sources: 0)).backedLine)
        let none = WhyContent(why([], sources: 0, reasons: [], recorded: false))
        XCTAssertNil(none.paragraph)
        XCTAssertNil(none.outletsHeading)
        XCTAssertNil(none.checked)
        XCTAssertEqual(none.notRecorded, WhyContent.notRecordedSentence)
    }
}

@MainActor
final class NowPlayingScreenTests: XCTestCase {
    private var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    private func opened(_ segments: [Segment] = chapters) async -> PlayerModelTests.Rig {
        let helper = PlayerModelTests()
        helper.dir = dir
        let rig = helper.rig(detail: episode(segments))
        await rig.model.open()
        return rig
    }

    private func seeks(_ rig: PlayerModelTests.Rig) -> [String] {
        rig.player.calls.filter { $0.hasPrefix("seek") }
    }

    private func kinds(_ rig: PlayerModelTests.Rig) -> [String] {
        rig.sink.events.map { "\($0.kind.rawValue) \($0.chapter)" }
    }

    func testTappingABlockPlaysFromTheChaptersStart() async {
        let r = await opened()
        r.model.pause()
        PlayingScreen.play(r.model, chapter: 2)
        XCTAssertEqual(r.model.position, 45)
        XCTAssertTrue(r.model.isPlaying)
        XCTAssertEqual(seeks(r), ["seek 45.0"])
    }

    func testADragSeeksOnceOnReleaseAndSendsOnlyThatSeeksEvents() async {
        let r = await opened()
        let layout = ScrubberLayout(
            segments: r.model.segments, listed: PlayingScreen.listed(r.model.segments),
            duration: r.model.duration, width: 350)
        var drag = ScrubDrag()
        for x in [10.0, 90, 200, 320] {
            drag.move(toX: x, in: layout)
            XCTAssertEqual(drag.position, layout.position(atX: x))
        }
        XCTAssertEqual(seeks(r), [])
        XCTAssertEqual(kinds(r), ["start 0"])
        drag.release(atX: layout.x(of: 150), in: layout) { r.model.seek(to: $0) }
        XCTAssertNil(drag.position)
        XCTAssertEqual(seeks(r).count, 1)
        XCTAssertEqual(r.model.position, 150, accuracy: 0.001)
        XCTAssertEqual(kinds(r), ["start 0", "skip 0", "start 4"])
    }

    func testRatingIsForTheStoryShownAtThePressAndIsSaidOnce() async {
        let r = await opened()
        PlayingScreen.play(r.model, chapter: 1)
        var said: [String] = []
        // Playback has moved on by the time the press is handled.
        r.model.seek(to: 130)
        await PlayingScreen.rate(r.model, chapter: 1, value: 1) { said.append($0) }
        XCTAssertEqual(r.api.rateSent.map(\.segmentID), [101])
        XCTAssertEqual(said, ["Saved for First story."])
        // The chosen one again does nothing.
        await PlayingScreen.rate(r.model, chapter: 1, value: 1) { said.append($0) }
        XCTAssertEqual(r.api.rateSent.count, 1)
        XCTAssertEqual(said.count, 1)
    }

    func testARefusedRatingGoesBackAndShowsTheSentence() async {
        let r = await opened()
        await PlayingScreen.rate(r.model, chapter: 1, value: -1) { _ in }
        r.api.rateResult = .failure(APIError.transport)
        var said: [String] = []
        await PlayingScreen.rate(r.model, chapter: 1, value: 1) { said.append($0) }
        XCTAssertEqual(r.model.rating(ofChapter: 1), -1)
        XCTAssertEqual(r.model.message, AuthModel.sentence(for: APIError.transport))
        XCTAssertEqual(said, [])
    }

    // MARK: the hosted screen

    func testTheScreenHasOneRatingPairAndTheStoryShown() async throws {
        let r = await opened()
        let found = try await hosted(PlayerView(model: r.model))
        let labels = found.map { $0.accessibilityLabel ?? "" }
        for label in ["More like this", "Less like this", "First story", "World",
                      "Sources and why you got this", "Skip to: First story", "Previous story",
                      "Back 15 seconds", "Pause", "Forward 30 seconds", "Next story", "Save to this phone"] {
            // The walk can meet one element twice, so count the places it is at.
            let places = Set(found.filter { $0.accessibilityLabel == label }.map { "\($0.accessibilityFrame)" })
            XCTAssertEqual(places.count, 1, "\(label) in \(labels)")
        }
        XCTAssertTrue(labels.contains("Skip to a story"), "\(labels)")
        XCTAssertFalse(labels.contains("Good morning"), "no chapter list")
        for label in ["More like this", "Less like this", "Sources and why you got this", "Previous story",
                      "Back 15 seconds", "Pause", "Forward 30 seconds", "Next story", "Save to this phone",
                      "Skip to: First story"] {
            XCTAssertGreaterThanOrEqual(try element(label, in: found).accessibilityFrame.height, 44, label)
        }
        XCTAssertTrue(try element("Skip to: First story", in: found).accessibilityTraits.contains(.selected))
        XCTAssertFalse(try element("Skip to: Second story", in: found).accessibilityTraits.contains(.selected))
        XCTAssertTrue(try element("First story", in: found).accessibilityTraits.contains(.header))
        XCTAssertFalse(try element("Next story", in: found).accessibilityTraits.contains(.notEnabled))
        // Read from the top down.
        let order = ["First story", "Sources and why you got this", "More like this", "Skip to: First story",
                     "Pause", "Save to this phone"]
        let tops = try order.map { try element($0, in: found).accessibilityFrame.minY }
        XCTAssertEqual(tops, tops.sorted(), "\(tops)")
    }

    func testAChosenRatingIsSelected() async throws {
        let r = await opened()
        await r.model.rate(chapter: 1, value: 1)
        let found = try await hosted(PlayerView(model: r.model))
        XCTAssertTrue(try element("More like this", in: found).accessibilityTraits.contains(.selected))
        XCTAssertFalse(try element("Less like this", in: found).accessibilityTraits.contains(.selected))
    }

    func testTrafficAndWeatherCannotBeRatedAndHasNoChipOrLink() async throws {
        let r = await opened()
        r.model.jump(toChapter: 3)
        let found = try await hosted(PlayerView(model: r.model))
        XCTAssertNoThrow(try element("Traffic and weather", in: found))
        for label in ["More like this", "Less like this"] {
            XCTAssertTrue(try element(label, in: found).accessibilityTraits.contains(.notEnabled), label)
        }
        let labels = found.compactMap(\.accessibilityLabel)
        XCTAssertFalse(labels.contains("Sources and why you got this"))
        XCTAssertFalse(labels.contains("World"))
        await PlayingScreen.rate(r.model, chapter: 3, value: 1) { _ in XCTFail("nothing was saved") }
        XCTAssertEqual(r.api.rateSent.count, 0)
    }

    func testNextIsDisabledOnTheLastListedChapter() async throws {
        let r = await opened()
        r.model.jump(toChapter: 4)
        let found = try await hosted(PlayerView(model: r.model))
        XCTAssertTrue(try element("Next story", in: found).accessibilityTraits.contains(.notEnabled))
        XCTAssertFalse(try element("Previous story", in: found).accessibilityTraits.contains(.notEnabled))
    }

    func testWithNoChaptersThereIsTheEpisodeTitleNoPairAndOneAdjustableBlock() async throws {
        let r = await opened([])
        let found = try await hosted(PlayerView(model: r.model))
        XCTAssertNoThrow(try element("Episode title", in: found))
        XCTAssertFalse(found.compactMap(\.accessibilityLabel).contains("More like this"))
        let block = try element("Position", in: found)
        XCTAssertTrue(block.accessibilityTraits.contains(.adjustable))
        block.accessibilityIncrement()
        XCTAssertEqual(r.model.position, 15)
        block.accessibilityDecrement()
        XCTAssertEqual(r.model.position, 0)
    }

    func testTheDownloadRowSavesRemovesAndSaysWhatFailed() async throws {
        let r = await opened()
        try FileManager.default.createDirectory(
            at: dir.appendingPathComponent("Episodes"), withIntermediateDirectories: true)
        FileManager.default.createFile(
            atPath: dir.appendingPathComponent("Episodes/7.mp3").path, contents: Data())
        var found = try await hosted(PlayerView(model: r.model))
        XCTAssertNoThrow(try element("Saved on this phone", in: found))
        r.model.removeDownload()
        found = try await hosted(PlayerView(model: r.model))
        XCTAssertNoThrow(try element("Save to this phone", in: found))
    }

    func testAFailedDownloadOffersTryAgainAndShowsSavingMeanwhile() async throws {
        let helper = PlayerModelTests()
        helper.dir = dir
        let store = DownloadStore(directory: dir.appendingPathComponent("Episodes"), session: StubProtocol.session())
        let r = helper.rig(detail: episode(), downloads: store)
        await r.model.open()
        StubProtocol.install { _ in .init(status: 500) }
        await r.model.download()
        var found = try await hosted(PlayerView(model: r.model))
        XCTAssertNoThrow(try element(DownloadStore.failedSentence, in: found))

        let release = DispatchSemaphore(value: 0)
        StubProtocol.install { _ in
            release.wait()
            return .init(status: 200)
        }
        XCTAssertTrue(try element("Try again", in: found).accessibilityActivate())
        found = try await hosted(PlayerView(model: r.model))
        let saving = found.compactMap(\.accessibilityLabel)
        release.signal()
        XCTAssertTrue(saving.contains(PlayingScreen.savingLine(0)), "\(saving)")
        for _ in 0..<50 where r.model.downloadState != .downloaded {
            try await Task.sleep(for: .milliseconds(100))
        }
        XCTAssertEqual(r.model.downloadState, .downloaded)
    }

    func testAFailedLoadShowsTheSentenceAndTryAgain() async throws {
        let helper = PlayerModelTests()
        helper.dir = dir
        let r = helper.rig(detail: episode())
        r.api.episodeResult = .failure(APIError.transport)
        await r.model.open()
        let found = try await hosted(PlayerView(model: r.model))
        XCTAssertNoThrow(try element(AuthModel.sentence(for: APIError.transport), in: found))
        XCTAssertNoThrow(try element("Try again", in: found))
    }

    func testAtTheLargestTextTheBottomStaysOnASmallPhone() async throws {
        let r = await opened()
        let size = CGSize(width: 375, height: 667)
        let found = try await hosted(
            PlayerView(model: r.model).environment(\.dynamicTypeSize, .accessibility5), size: size)
        for label in ["Skip to: First story", "Pause", "Next story", "Save to this phone"] {
            let frame = try element(label, in: found).accessibilityFrame
            XCTAssertLessThanOrEqual(frame.maxY, size.height, label)
            XCTAssertGreaterThanOrEqual(frame.minY, 0, label)
        }
        XCTAssertNoThrow(try element("First story", in: found))
    }

    /// The tallest the bottom gets: a refused rating's sentence over a failed download's.
    func testBothSentencesLeaveTheBottomWholeOnSmallPhones() async throws {
        let store = DownloadStore(
            directory: dir.appendingPathComponent("Episodes"), session: StubProtocol.session())
        let helper = PlayerModelTests()
        helper.dir = dir
        let r = helper.rig(detail: episode(), downloads: store)
        await r.model.open()
        StubProtocol.install { _ in .init(status: 500) }
        await r.model.download()
        r.api.rateResult = .failure(APIError.transport)
        await r.model.rate(chapter: 1, value: 1)
        // The SE and the 17e, each less its status bar, navigation bar and home bar.
        for size in [CGSize(width: 375, height: 603), CGSize(width: 390, height: 719)] {
            let found = try await hosted(
                PlayerView(model: r.model).environment(\.dynamicTypeSize, .accessibility5), size: size)
            let message = try element(AuthModel.sentence(for: APIError.transport), in: found)
                .accessibilityFrame
            let block = try element("Skip to: First story", in: found).accessibilityFrame
            let pause = try element("Pause", in: found).accessibilityFrame
            let sentence = try element(DownloadStore.failedSentence, in: found).accessibilityFrame
            let retry = try element("Try again", in: found).accessibilityFrame
            XCTAssertGreaterThanOrEqual(message.minY, 0)
            XCTAssertLessThanOrEqual(message.maxY, block.minY + 1)
            XCTAssertGreaterThanOrEqual(sentence.minY, pause.maxY)
            XCTAssertLessThanOrEqual(sentence.maxY, size.height, "\(size)")
            XCTAssertLessThanOrEqual(retry.maxY, size.height, "\(size)")
        }
    }

    func testTheBarHasCloseTheDayAndTheSpeed() async throws {
        let api = FakeAPI()
        api.episodeResult = .success(episode())
        let services = PlayerServices(
            api: api, queue: ListenQueue(api: api, fileURL: dir.appendingPathComponent("queue.json")),
            downloads: DownloadStore(directory: dir.appendingPathComponent("audio")), reachability: nil,
            now: { Date(timeIntervalSince1970: 1_798_552_800) },  // 2026-12-29
            makeAudioPlayer: { FakeAudioPlayer() }, makeNowPlaying: { FakeNowPlaying() },
            makeRemote: { FakeRemote() })
        await services.open(episodeID: 7).value
        let found = try await hosted(NowPlayingCover(services: services, timeZone: "America/New_York"))
        for label in ["Close", "Thursday’s episode", "Playback speed, 1 times"] {
            XCTAssertNoThrow(try element(label, in: found))
        }
        // On the page margins, with whole targets.
        let close = try element("Close", in: found).accessibilityFrame
        let speed = try element("Playback speed, 1 times", in: found).accessibilityFrame
        XCTAssertEqual(close.minX, Theme.pageMargin, accuracy: 1)
        XCTAssertEqual(speed.maxX, 390 - Theme.pageMargin, accuracy: 1)
        for frame in [close, speed] {
            XCTAssertGreaterThanOrEqual(frame.width, 44)
            XCTAssertGreaterThanOrEqual(frame.height, 44)
        }
    }

    /// A failed stream fetches the episode again: the screen says so until it lands, and the
    /// bottom stays whole on the SE with the spinner over a failed download's sentence.
    func testAReloadShowsASpinnerUntilItLands() async throws {
        let store = DownloadStore(
            directory: dir.appendingPathComponent("Episodes"), session: StubProtocol.session())
        let helper = PlayerModelTests()
        helper.dir = dir
        let r = helper.rig(detail: episode(), downloads: store)
        await r.model.open()
        StubProtocol.install { _ in .init(status: 500) }
        await r.model.download()
        let (held, release) = AsyncStream.makeStream(of: Void.self)
        r.api.episodeHook = { _ in for await _ in held { break } }
        r.model.playbackFailed()
        r.model.play()
        XCTAssertNil(r.model.message)
        let size = CGSize(width: 375, height: 603)
        let view = PlayerView(model: r.model).environment(\.dynamicTypeSize, .accessibility5)
        var found = try await hosted(view, size: size)
        let spinner = try element("Loading", in: found).accessibilityFrame
        XCTAssertGreaterThanOrEqual(spinner.minY, 0)
        XCTAssertLessThanOrEqual(
            spinner.maxY, try element("Skip to: First story", in: found).accessibilityFrame.minY + 1)
        for label in ["Play", "Next story", DownloadStore.failedSentence, "Try again"] {
            XCTAssertLessThanOrEqual(try element(label, in: found).accessibilityFrame.maxY, size.height, label)
        }
        release.yield()
        await r.model.reloading?.value
        found = try await hosted(view, size: size)
        XCTAssertFalse(found.compactMap(\.accessibilityLabel).contains("Loading"))
    }

    // MARK: the sheet

    /// The section's colour is the header's: it scrolls away with it, and fills above it however
    /// far the sheet is pulled.
    func testTheSectionColourStaysWithTheHeader() async throws {
        let names = (1...11).map { ("Outlet \($0)", String?.none) }
        let view = SegmentWhyView(
            title: "A headline", section: "world", content: WhyContent(why(names, sources: 11)))
        _ = try await hosted(view, size: CGSize(width: 375, height: 603))
        let window = try XCTUnwrap(windows.last)
        let scroll = try XCTUnwrap(elements(window).compactMap { $0 as? UIScrollView }.first)
        // Left of the page margin, where there is never text.
        let header = try pixel(of: window, at: CGPoint(x: 5, y: 10))
        let page = try pixel(of: window, at: CGPoint(x: 5, y: 598))
        XCTAssertNotEqual(header, page)

        scroll.contentOffset.y = 300
        try await Task.sleep(for: .milliseconds(300))
        XCTAssertEqual(scroll.contentOffset.y, 300, "the sheet did not scroll")
        XCTAssertEqual(try pixel(of: window, at: CGPoint(x: 5, y: 10)), page, "a strip stayed behind")

        scroll.contentOffset.y = -200
        try await Task.sleep(for: .milliseconds(300))
        for y in [10.0, 100, 195] {
            XCTAssertEqual(try pixel(of: window, at: CGPoint(x: 5, y: y)), header, "a gap at \(y)")
        }
    }

    private func pixel(of window: UIWindow, at point: CGPoint) throws -> [UInt8] {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let image = UIGraphicsImageRenderer(size: window.bounds.size, format: format).image { _ in
            window.drawHierarchy(in: window.bounds, afterScreenUpdates: true)
        }
        let cropped = try XCTUnwrap(image.cgImage?.cropping(to: CGRect(origin: point, size: CGSize(width: 1, height: 1))))
        var rgba = [UInt8](repeating: 0, count: 4)
        let context = try XCTUnwrap(CGContext(
            data: &rgba, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        context.draw(cropped, in: CGRect(x: 0, y: 0, width: 1, height: 1))
        return rgba
    }

    func testTheSheetForOneStory() async throws {
        let content = WhyContent(why([("Linked", "https://example.com/a"), ("Plain", nil)], sources: 1))
        let found = try await hosted(SegmentWhyView(title: "A headline", section: "world", content: content))
        for label in ["Done", "A headline", "Why you got this", "You follow this.", "Reported by two outlets",
                      "Backed by 1 source", "Plain", WhyContent.checkedSentence] {
            XCTAssertNoThrow(try element(label, in: found))
        }
        for label in ["A headline", "Why you got this", "Reported by two outlets"] {
            XCTAssertTrue(try element(label, in: found).accessibilityTraits.contains(.header), label)
        }
        let link = try element("Linked", in: found)
        XCTAssertTrue(link.accessibilityTraits.contains(.link))
        XCTAssertEqual(link.accessibilityHint, "Opens the article")
        XCTAssertGreaterThanOrEqual(link.accessibilityFrame.height, 60)
        XCTAssertFalse(try element("Plain", in: found).accessibilityTraits.contains(.link))
        XCTAssertGreaterThanOrEqual(try element("Done", in: found).accessibilityFrame.height, 44)
    }

    // MARK: hosting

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

    private var windows: [UIWindow] = []

    private func element(_ label: String, in found: [NSObject]) throws -> NSObject {
        try XCTUnwrap(
            found.first { $0.accessibilityLabel == label },
            "\(label) in \(found.compactMap(\.accessibilityLabel))")
    }

    /// SwiftUI builds its accessibility tree only for an assistive client. This is the switch UI
    /// automation uses, in the simulator's own library; it is put back afterwards.
    private func setAutomation(_ on: Bool) throws {
        let library = try XCTUnwrap(
            dlopen((ProcessInfo.processInfo.environment["IPHONE_SIMULATOR_ROOT"] ?? "") + "/usr/lib/libAccessibility.dylib", RTLD_NOW))
        let symbol = try XCTUnwrap(dlsym(library, "_AXSSetAutomationEnabled"))
        unsafeBitCast(symbol, to: (@convention(c) (Int32) -> Void).self)(on ? 1 : 0)
    }

    private func hosted(_ view: some View, size: CGSize = CGSize(width: 390, height: 763)) async throws -> [NSObject] {
        try setAutomation(true)
        addTeardownBlock { @MainActor in
            self.windows.forEach { $0.isHidden = true }
            self.windows = []
            try self.setAutomation(false)
        }
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(origin: .zero, size: size)
        window.rootViewController = UIHostingController(rootView: view.background(Theme.playerBackground))
        window.makeKeyAndVisible()
        windows.append(window)
        try await Task.sleep(for: .seconds(1))
        return elements(window.rootViewController!.view)
    }
}
