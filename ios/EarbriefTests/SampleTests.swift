// EAR-B49: the sample screens' arguments, data and silent player.
import XCTest
@testable import Earbrief

#if DEBUG
final class SampleRequestTests: XCTestCase {
    private func parse(_ arguments: String) throws -> SampleRequest? {
        try SampleRequest.parse(["Earbrief"] + arguments.split(separator: " ").map(String.init))
    }

    private func message(_ arguments: String) -> String? {
        do {
            _ = try parse(arguments)
            return nil
        } catch {
            return (error as? SampleRequest.Invalid)?.message
        }
    }

    func testArguments() throws {
        XCTAssertNil(try parse(""))
        XCTAssertNil(try parse("-screen mix"))
        XCTAssertEqual(try parse("-sample ready"), SampleRequest(scenario: .ready, screen: .today))
        XCTAssertEqual(try parse("-sample empty -screen mix"), SampleRequest(scenario: .empty, screen: .mix))
    }

    func testUnknownNamesStopWithAClearMessage() {
        XCTAssertEqual(message("-sample nope"), 
            "Unknown sample scenario 'nope'. Known: ready, empty, making, offline, missed, offline-empty, "
                + "missed-empty, no-sections, weather, unsaved, linked.")
        XCTAssertEqual(
            message("-sample ready -screen nope"),
                        "Unknown sample screen 'nope'. Known: today, earlier, mix, playing, mini, why, settings, "
                + "time-zone, another-app, import, apple, sign-in, sign-in-link, no-invite, pick-topics, pick-app, "
                + "connect, no-listener.")
        XCTAssertNotNil(message("-sample"))
        XCTAssertEqual(message("-sample empty -screen mini"), "Sample screen 'mini' needs an episode; 'empty' has none.")
    }

    func testReadyHoldsWhatTheScreensMustShow() {
        let data = SampleData(scenario: .ready)
        XCTAssertGreaterThanOrEqual(data.episodes.count, 3)
        XCTAssertTrue(data.episodes.contains { $0.title.count > 80 })
        let segments = data.details[data.episodes[0].id]?.segments ?? []
        let keys = Set(segments.compactMap(\.section?.key))
        XCTAssertEqual(keys, ["world", "business", "tech", "science", "sports"])
        XCTAssertTrue(segments.contains { $0.segmentID != nil && $0.section == nil })
        XCTAssertTrue(SampleData(scenario: .empty).episodes.isEmpty)
    }

    /// The shapes `Rule.plain()` gives a rule that is not a style note.
    func testSampleWordsAreSentencesTheServerWrites() async throws {
        let rules = try await SampleAPI(data: SampleData(scenario: .ready)).rules().flatMap(\.rules)
        XCTAssertEqual(rules.map(\.text), ["More harbours", "No celebrity news", "More tide gates and flood walls"])
        for rule in rules {
            XCTAssertNotNil(rule.text.range(of: "^(More|Less|No|The same amount of) ", options: .regularExpression))
        }
    }

    func testAppleIsNotLinkedAsDrawnAndOneSampleIsLinked() async throws {
        let ready = try await SampleAPI(data: SampleData(scenario: .ready)).me()
        let linked = try await SampleAPI(data: SampleData(scenario: .linked)).me()
        XCTAssertFalse(ready.appleLinked)
        XCTAssertTrue(linked.appleLinked)
    }

    @MainActor
    func testTheSilentClockMovesOnlyWhilePlaying() async throws {
        let player = SilentAudioPlayer()
        player.load(try XCTUnwrap(URL(string: "https://example.com/a.mp3?seconds=60")))
        try await Task.sleep(for: .milliseconds(700))
        XCTAssertEqual(player.position, 0)
        player.play()
        try await Task.sleep(for: .milliseconds(1200))
        player.pause()
        let paused = player.position
        XCTAssertGreaterThan(paused, 0)
        try await Task.sleep(for: .milliseconds(700))
        XCTAssertEqual(player.position, paused)
    }
}
#endif
