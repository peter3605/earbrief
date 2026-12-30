// EAR-B52: Your mix and Settings.
import SwiftUI
import XCTest
@testable import Earbrief

/// Holds each call until the test lets it go.
@MainActor
final class Held {
    private(set) var arrived = 0
    private var waiting: [CheckedContinuation<Void, Never>] = []

    func wait() async {
        arrived += 1
        await withCheckedContinuation { waiting.append($0) }
    }

    /// Returns once `count` calls have come in.
    func reached(_ count: Int, file: StaticString = #filePath, line: UInt = #line) async {
        for _ in 0..<1000 {
            if arrived >= count { return }
            await Task.yield()
        }
        XCTFail("only \(arrived) of \(count) calls arrived", file: file, line: line)
    }

    func release() { waiting.removeFirst().resume() }
}

@MainActor
final class Heard {
    private(set) var sentences: [String] = []
    func hear(_ sentence: String) { sentences.append(sentence) }
}

@MainActor
final class TopicAutosaveTests: XCTestCase {
    private let offline = "Can't reach earbrief. Check your connection."
    private let api = FakeAPI()
    private let held = Held()
    private let heard = Heard()
    private var live = true

    private func loaded(_ chosen: [String] = ["world"]) async -> TopicsModel {
        api.topicsResult = .success(["world", "tech", "sports"].map { topic($0, chosen: chosen.contains($0)) })
        let model = TopicsModel(api: api, isLive: { self.live }, announce: heard.hear)
        await model.load()
        api.setTopicsHook = { [held] in await held.wait() }
        return model
    }

    func testOneTapSavesTheWholeListOnce() async {
        let model = await loaded()
        model.tap("sports")
        XCTAssertEqual(model.chosen, ["world", "sports"], "shown at once")
        await held.reached(1)
        XCTAssertEqual(model.saved, ["world"])
        held.release()
        await model.saving?.value
        XCTAssertEqual(api.setTopicsSent, [["world", "sports"]])
        XCTAssertEqual(model.saved, ["world", "sports"])
        XCTAssertNil(model.message)
        XCTAssertEqual(heard.sentences, ["Saved."])
    }

    func testTapsDuringASaveSendOnlyTheLastChoiceAfterwards() async {
        let model = await loaded()
        model.tap("tech")
        await held.reached(1)
        model.tap("sports")
        model.tap("tech")
        model.tap("world")
        XCTAssertEqual(api.setTopicsSent.count, 1, "one request out at a time")
        held.release()
        await held.reached(2)
        XCTAssertTrue(heard.sentences.isEmpty, "a save is still out")
        held.release()
        await model.saving?.value
        XCTAssertEqual(api.setTopicsSent, [["world", "tech"], ["sports"]])
        XCTAssertEqual(model.saved, ["sports"])
        XCTAssertEqual(heard.sentences, ["Saved."])
    }

    func testAFailurePutsTheConfirmedChoiceBackAndSaysSo() async {
        let model = await loaded()
        model.tap("tech")
        await held.reached(1)
        model.tap("sports")
        api.setTopicsResult = .failure(APIError.transport)
        held.release()
        await model.saving?.value
        XCTAssertEqual(model.chosen, ["world"])
        XCTAssertEqual(api.setTopicsSent.count, 1, "what was waiting is dropped")
        XCTAssertEqual(model.message, "That change wasn't saved. \(offline)")
        XCTAssertEqual(heard.sentences, [model.message ?? ""])
        api.setTopicsResult = .success([])
        model.tap("tech")
        XCTAssertNil(model.message, "the next tap clears it")
        await held.reached(2)
        held.release()
        await model.saving?.value
    }

    func testAFailureAfterASuccessGoesBackToWhatTheServerTook() async {
        let model = await loaded()
        model.tap("tech")
        await held.reached(1)
        model.tap("sports")
        held.release()
        await held.reached(2)
        api.setTopicsResult = .failure(APIError.rateLimited)
        held.release()
        await model.saving?.value
        XCTAssertEqual(model.chosen, ["world", "tech"])
    }

    func testTheLastTopicCannotGoOff() async {
        let model = await loaded()
        model.tap("world")
        XCTAssertEqual(model.chosen, ["world"])
        XCTAssertEqual(model.message, "Pick at least one topic.")
        XCTAssertTrue(api.setTopicsSent.isEmpty)
    }

    func testALoadAskedBeforeATapDoesNotOverwriteIt() async {
        let model = await loaded()
        let load = Held()
        api.topicsHook = { await load.wait() }
        let refresh = Task { await model.load() }
        await load.reached(1)
        model.tap("tech")
        await held.reached(1)
        held.release()
        await model.saving?.value
        load.release()
        await refresh.value
        XCTAssertEqual(model.chosen, ["world", "tech"])
        XCTAssertEqual(model.saved, ["world", "tech"])
    }

    func testALoadWhileASaveIsOutDoesNotTouchTheChoice() async {
        let model = await loaded()
        model.tap("tech")
        await held.reached(1)
        await model.load()
        XCTAssertEqual(model.chosen, ["world", "tech"])
        held.release()
        await model.saving?.value
    }

    func testALoadWithNothingPendingTakesTheServersChoice() async {
        let model = await loaded()
        api.topicsResult = .success([topic("world"), topic("tech", chosen: true)])
        await model.load()
        XCTAssertEqual(model.chosen, ["tech"])
    }

    func testNothingWaitingIsSentAfterSignOut() async {
        let model = await loaded()
        model.tap("tech")
        await held.reached(1)
        model.tap("sports")
        live = false
        held.release()
        await model.saving?.value
        XCTAssertEqual(api.setTopicsSent.count, 1)
        model.tap("sports")
        await model.saving?.value
        XCTAssertEqual(api.setTopicsSent.count, 1)
    }

    func testALoginThatEndedIsNotLiveEvenWhenAnotherBegins() async {
        api.meResult = .success(sampleMe)
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        let isLive = auth.liveLogin()
        XCTAssertTrue(isLive())
        await auth.signOut()
        XCTAssertFalse(isLive())
        await auth.signIn(pastedLink: "https://earbrief.peterho.dev/signin?token=abcdefghijklmnopqrstuvwxyz")
        XCTAssertFalse(isLive())
    }

    func testTopicsAndWordsFailApart() async {
        api.topicsResult = .failure(APIError.transport)
        api.rulesResults = [.success([ruleGroup()])]
        let topics = TopicsModel(api: api)
        let words = RulesModel(api: api)
        await topics.load()
        await words.load()
        XCTAssertEqual(topics.loadError, offline)
        XCTAssertNil(words.loadError)
        XCTAssertFalse(words.rows.isEmpty)
        api.topicsResult = .success([topic("world", chosen: true)])
        api.rulesResults = [.failure(APIError.transport)]
        await topics.load()
        await words.load()
        XCTAssertNil(topics.loadError)
        XCTAssertEqual(words.loadError, offline)
        XCTAssertEqual(topics.chosen, ["world"])
    }
}

@MainActor
final class WordsTests: XCTestCase {
    func testAFailedAddKeepsTheTypedText() async {
        let api = FakeAPI()
        let heard = Heard()
        api.addRuleResult = .failure(APIError.transport)
        let model = RulesModel(api: api, announce: heard.hear)
        model.draft = "less golf"
        await model.add()
        XCTAssertEqual(model.draft, "less golf")
        XCTAssertEqual(heard.sentences, ["Can't reach earbrief. Check your connection."])
    }

    func testWordsTypedWhileAddWorksAreKept() async {
        let api = FakeAPI()
        let held = Held()
        api.addRuleHook = { await held.wait() }
        let model = RulesModel(api: api, announce: { _ in })
        model.draft = "less golf"
        let adding = Task { await model.add() }
        await held.reached(1)
        model.draft = "less golf, more tennis"
        held.release()
        await adding.value
        XCTAssertEqual(model.draft, "less golf, more tennis")
    }

    func testAFailedSwitchIsAnnouncedAndGoesBack() async {
        let api = FakeAPI()
        let heard = Heard()
        api.rulesResults = [.success([ruleGroup()])]
        api.setRuleResult = .failure(APIError.transport)
        let model = RulesModel(api: api, announce: heard.hear)
        await model.load()
        await model.toggle(preferenceID: 1, index: 0)
        XCTAssertTrue(model.groups[0].rules[0].active)
        XCTAssertEqual(heard.sentences, ["Can't reach earbrief. Check your connection."])
    }

    func testRowsAreFlatAndShowWhatWasNotUnderstood() {
        func group(_ id: Int, signup: Bool, rules: [RuleItem]) -> RuleGroup {
            RuleGroup(id: id, text: "said \(id)", createdAt: "2026-12-01", fromSignup: signup, rules: rules)
        }
        let rows = WordsRow.rows([
            group(3, signup: false, rules: []),
            group(2, signup: false, rules: [RuleItem(index: 0, text: "Less golf", active: false)]),
            group(1, signup: true, rules: []),
        ])
        XCTAssertEqual(rows, [
            .unread(preferenceID: 3, text: "said 3"),
            .setting(preferenceID: 2, index: 0, text: "Less golf", active: false),
        ])
    }

    func testNothingSaidIsKnownOnlyOnceLoaded() async {
        let model = RulesModel(api: FakeAPI())
        XCTAssertFalse(model.loaded)
        await model.load()
        XCTAssertTrue(model.loaded)
        XCTAssertTrue(model.rows.isEmpty)
    }
}

@MainActor
final class SettingsModelTests: XCTestCase {
    private func me(zone: String) -> Me {
        Me(email: "a@x.test", status: "active", appleLinked: false,
           listener: ListenerInfo(name: "A", started: true, timeZone: zone))
    }

    func testZoneNames() {
        XCTAssertEqual(ZoneName.city("America/New_York"), "New York")
        XCTAssertEqual(ZoneName.city("America/Argentina/Buenos_Aires"), "Buenos Aires")
        XCTAssertEqual(ZoneName.city("UTC"), "UTC")
        XCTAssertTrue(ZoneName.all(with: "Mars/Olympus").contains("Mars/Olympus"))
        XCTAssertEqual(ZoneName.search(["Europe/Paris", "America/New_York"], for: " new york "), ["America/New_York"])
    }

    func testTheSavedZoneComesFirstAndASearchStillFindsEverything() {
        let rows = ZoneName.rows(saved: "Europe/Paris", query: "  ")
        XCTAssertEqual(rows.first, "Europe/Paris")
        XCTAssertEqual(rows.all, ZoneName.all(with: "Europe/Paris"))
        let found = ZoneName.rows(saved: "Europe/Paris", query: "abidjan")
        XCTAssertNil(found.first)
        XCTAssertEqual(found.all, ["Africa/Abidjan"])
        XCTAssertEqual(ZoneName.rows(saved: "Europe/Paris", query: "paris").all, ["Europe/Paris"])
        XCTAssertNil(ZoneName.rows(saved: nil, query: "").first)
    }

    func testASavedZoneShowsEvenIfReadingMeFails() async {
        let api = FakeAPI()
        api.meResult = .success(me(zone: "UTC"))
        let saved = SavedEpisodes(
            fileURL: nil, downloads: DownloadStore(directory: FileManager.default.temporaryDirectory))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"), saved: saved)
        await auth.start()
        let model = TimeZoneModel(api: api, isLive: auth.liveLogin(), apply: { auth.timeZoneSaved($0) })
        api.meResult = .failure(APIError.transport)
        api.timeZoneDelivery = "Ready by breakfast."
        let ok = await model.save("Europe/Paris")
        XCTAssertTrue(ok)
        XCTAssertEqual(api.timeZoneSent, ["Europe/Paris"])
        var expected = me(zone: "Europe/Paris")
        expected = Me(
            email: expected.email, status: expected.status, appleLinked: expected.appleLinked,
            listener: ListenerInfo(
                name: "A", started: true, timeZone: "Europe/Paris", delivery: "Ready by breakfast."))
        XCTAssertEqual(auth.state, .signedIn(expected))
        XCTAssertEqual(saved.me, expected)
        XCTAssertEqual(api.meCalls, 1, "no refresh is needed")
    }

    /// EI-4: the zone goes to the login that asked and no other.
    func testAZoneReplyForAnEndedLoginTouchesNoOtherLogin() async {
        for result: Result<Void, Error> in [.success(()), .failure(APIError.transport)] {
            let api = FakeAPI()
            let held = Held()
            let heard = Heard()
            api.meResult = .success(me(zone: "UTC"))
            api.timeZoneResult = result
            api.timeZoneHook = { await held.wait() }
            let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
            await auth.start()
            let model = TimeZoneModel(
                api: api, isLive: auth.liveLogin(), apply: { auth.timeZoneSaved($0) },
                announce: heard.hear)
            let saving = Task { await model.save("Europe/Paris") }
            await held.reached(1)
            await auth.signOut()
            await auth.signInWithApple(identityToken: "i", nonce: "n")
            XCTAssertEqual(auth.state, .signedIn(me(zone: "UTC")))
            held.release()
            let ok = await saving.value
            XCTAssertFalse(ok)
            XCTAssertNil(model.message)
            XCTAssertTrue(heard.sentences.isEmpty)
            XCTAssertEqual(auth.state, .signedIn(me(zone: "UTC")))
        }
    }

    func testOnlyZonesTheServerTakesAreListed() {
        let all = ZoneName.all(with: nil)
        XCTAssertFalse(all.contains("GMT"))
        XCTAssertTrue(all.contains("UTC"))
        XCTAssertTrue(all.contains("America/New_York"))
        XCTAssertTrue(all.contains("America/Argentina/Buenos_Aires"))
        XCTAssertEqual(all.filter { !$0.contains("/") }, ["UTC"])
        XCTAssertFalse(all.contains { $0.hasPrefix("Etc/") || $0.hasPrefix("US/") })
        XCTAssertEqual(all.filter { $0 == "UTC" }.count, 1)
        XCTAssertTrue(ZoneName.all(with: "GMT").contains("GMT"), "a saved odd one is kept")
    }

    func testAFailedTimeZoneKeepsTheOldOne() async {
        let api = FakeAPI()
        api.meResult = .success(me(zone: "UTC"))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        api.timeZoneResult = .failure(APIError.notFound)
        let heard = Heard()
        let model = TimeZoneModel(api: api, apply: { auth.timeZoneSaved($0) }, announce: heard.hear)
        let saved = await model.save("Europe/Paris")
        XCTAssertFalse(saved)
        XCTAssertEqual(model.message, "Something went wrong. Try again.")
        XCTAssertEqual(heard.sentences, ["Something went wrong. Try again."])
        XCTAssertEqual(api.meCalls, 1, "me is not asked for again")
        XCTAssertEqual(auth.state, .signedIn(me(zone: "UTC")))
    }

    func testEveryImportReplyHasItsSentence() async {
        let cases: [(Result<Int, Error>, String)] = [
            (.success(4), "Imported. Your next episode takes them into account."),
            (.success(0), "There was nothing new to add from that list."),
            (.failure(APIError.invalid("opml")), "That file isn't a podcast list we can read. Nothing was saved."),
            (.failure(APIError.invalid("no_shows")), "We found no podcasts in that file. Nothing was saved."),
            (.failure(APIError.server(503)), "We couldn't read that right now. Nothing was saved. Try again later."),
            (.failure(APIError.rateLimited), "Too many tries. Wait an hour and try again."),
            (.failure(APIError.transport), "Can't reach earbrief. Check your connection."),
            (.failure(APIError.notFound), "Something went wrong. Try again."),
        ]
        for (result, sentence) in cases {
            let api = FakeAPI()
            api.importResult = result
            let heard = Heard()
            let model = ImportModel(api: api, announce: heard.hear)
            await model.use(Data("<opml/>".utf8))
            XCTAssertEqual(model.message, sentence)
            XCTAssertEqual(heard.sentences, [sentence])
            XCTAssertEqual(api.importSent, ["<opml/>"])
            XCTAssertFalse(model.isWorking)
        }
    }

    func testAFileTheAppRefusesIsNotSent() async {
        for data in [nil, Data([0xE9]), Data(count: 1_000_001)] {
            let api = FakeAPI()
            let model = ImportModel(api: api, announce: { _ in })
            await model.use(data)
            XCTAssertEqual(model.message, ImportModel.badFile)
            XCTAssertTrue(api.importSent.isEmpty)
        }
    }

    func testImportingIsKnownWhileItRunsAndIsNotStartedTwice() async {
        let api = FakeAPI()
        let held = Held()
        api.importHook = { await held.wait() }
        let model = ImportModel(api: api, announce: { _ in })
        let first = Task { await model.use(Data("<opml/>".utf8)) }
        await held.reached(1)
        XCTAssertTrue(model.isWorking)
        model.leave()
        await model.use(Data("<opml/>".utf8))
        XCTAssertEqual(api.importSent.count, 1)
        held.release()
        await first.value
        XCTAssertEqual(model.message, ImportModel.added, "kept to be read")
        model.leave()
        XCTAssertNil(model.message)
    }

    /// EI-4: a reply that lands after the login ended is neither shown nor announced.
    func testRepliesAfterTheLoginEndedSayNothing() async {
        let api = FakeAPI()
        let held = Held()
        let heard = Heard()
        var live = true
        api.topicsResult = .success([topic("world", chosen: true), topic("tech")])
        let topics = TopicsModel(api: api, isLive: { live }, announce: heard.hear)
        await topics.load()
        api.setTopicsHook = { await held.wait() }
        api.importHook = { await held.wait() }
        let importing = ImportModel(api: api, isLive: { live }, announce: heard.hear)
        topics.tap("tech")
        let using = Task { await importing.use(Data("<opml/>".utf8)) }
        await held.reached(2)
        live = false
        held.release()
        held.release()
        await topics.saving?.value
        await using.value
        XCTAssertNil(importing.message)
        XCTAssertEqual(topics.saved, ["world"])
        XCTAssertTrue(heard.sentences.isEmpty)
    }

    func testAnAddReplyAfterTheLoginEndedChangesNothing() async {
        let replies: [Result<RuleAdded, Error>] = [
            .success(RuleAdded(status: "added", preferenceID: 1, ruleCount: 1)), .failure(APIError.transport),
            .failure(APIError.invalid("empty")), .failure(APIError.invalid("too_long")),
        ]
        for reply in replies {
            let api = FakeAPI()
            let held = Held()
            let heard = Heard()
            var live = true
            api.addRuleResult = reply
            api.addRuleHook = { await held.wait() }
            let model = RulesModel(api: api, isLive: { live }, announce: heard.hear)
            model.draft = "less golf"
            let adding = Task { await model.add() }
            await held.reached(1)
            live = false
            held.release()
            await adding.value
            XCTAssertNil(model.message)
            XCTAssertEqual(model.draft, "less golf")
            XCTAssertEqual(api.rulesCalls, 0, "no reload")
            XCTAssertTrue(heard.sentences.isEmpty)
        }
    }

    func testASwitchReplyAfterTheLoginEndedChangesNothing() async {
        for result: Result<Void, Error> in [.success(()), .failure(APIError.transport)] {
            let api = FakeAPI()
            let held = Held()
            let heard = Heard()
            var live = true
            api.rulesResults = [.success([ruleGroup()])]
            api.setRuleResult = result
            api.setRuleHook = { await held.wait() }
            let model = RulesModel(api: api, isLive: { live }, announce: heard.hear)
            await model.load()
            let switching = Task { await model.toggle(preferenceID: 1, index: 0) }
            await held.reached(1)
            let shown = model.groups
            live = false
            held.release()
            await switching.value
            XCTAssertEqual(model.groups, shown)
            XCTAssertNil(model.message)
            XCTAssertTrue(heard.sentences.isEmpty)
        }
    }

    func testAWordsLoadAfterTheLoginEndedChangesNothing() async {
        for result: Result<[RuleGroup], Error> in [.success([ruleGroup()]), .failure(APIError.transport)] {
            let api = FakeAPI()
            let held = Held()
            var live = true
            api.rulesResults = [result]
            api.rulesHook = { await held.wait() }
            let model = RulesModel(api: api, isLive: { live }, announce: { _ in })
            let loading = Task { await model.load() }
            await held.reached(1)
            live = false
            held.release()
            await loading.value
            XCTAssertFalse(model.loaded)
            XCTAssertTrue(model.groups.isEmpty)
            XCTAssertNil(model.loadError)
        }
    }

    func testTheReloadAfterAnAddChangesNothingOnceTheLoginEnded() async {
        for result: Result<[RuleGroup], Error> in [.success([ruleGroup()]), .failure(APIError.transport)] {
            let api = FakeAPI()
            let held = Held()
            let heard = Heard()
            var live = true
            api.addRuleResult = .success(RuleAdded(status: "added", preferenceID: 1, ruleCount: 1))
            api.rulesResults = [result]
            api.rulesHook = { await held.wait() }
            let model = RulesModel(api: api, isLive: { live }, announce: heard.hear)
            model.draft = "less golf"
            let adding = Task { await model.add() }
            await held.reached(1)
            live = false
            held.release()
            await adding.value
            XCTAssertFalse(model.loaded)
            XCTAssertTrue(model.groups.isEmpty)
            XCTAssertEqual(heard.sentences, [RulesModel.added], "said while still signed in")
        }
    }

    func testAZoneReplyAfterTheLoginEndedChangesNothing() async {
        for result: Result<Void, Error> in [.success(()), .failure(APIError.transport)] {
            let api = FakeAPI()
            let held = Held()
            let heard = Heard()
            var live = true
            var applied: [TimeZoneReply] = []
            api.timeZoneResult = result
            api.timeZoneHook = { await held.wait() }
            let model = TimeZoneModel(
                api: api, isLive: { live }, apply: { applied.append($0) }, announce: heard.hear)
            let saving = Task { await model.save("UTC") }
            await held.reached(1)
            live = false
            held.release()
            let ok = await saving.value
            XCTAssertFalse(ok)
            XCTAssertTrue(applied.isEmpty)
            XCTAssertNil(model.message)
            XCTAssertTrue(heard.sentences.isEmpty)
        }
    }

    func testA404FromANewRouteDoesNotSignTheListenerOut() async {
        StubProtocol.install { _ in StubProtocol.Reply(status: 404, body: #"{"error":"not_found"}"#) }
        let tokens = MemoryTokenStore(token: "t")
        let api = APIClient(baseURL: URL(string: "https://x.test")!, tokens: tokens, session: StubProtocol.session())
        let auth = AuthModel(api: api, tokens: tokens)
        let zone = TimeZoneModel(api: api, apply: { auth.timeZoneSaved($0) }, announce: { _ in })
        let saved = await zone.save("UTC")
        let importing = ImportModel(api: api, announce: { _ in })
        await importing.use(Data("<opml/>".utf8))
        XCTAssertFalse(saved)
        XCTAssertEqual(zone.message, "Something went wrong. Try again.")
        XCTAssertEqual(importing.message, "Something went wrong. Try again.")
        XCTAssertEqual(tokens.load(), "t")
    }

    func testTheNewRoutesSendAndReadTheSchemasNames() async throws {
        StubProtocol.install { request in
            request.url?.path == "/api/v1/me/shows"
                ? StubProtocol.Reply(status: 200, body: #"{"added":3}"#)
                : StubProtocol.Reply(status: 200, body: #"{"time_zone":"UTC","delivery":null}"#)
        }
        let api = APIClient(
            baseURL: URL(string: "https://x.test")!, tokens: MemoryTokenStore(token: "t"),
            session: StubProtocol.session())
        let reply = try await api.setTimeZone("UTC")
        let added = try await api.importShows(opml: "<opml/>")
        XCTAssertEqual(reply, TimeZoneReply(timeZone: "UTC", delivery: nil))
        XCTAssertEqual(added, 3)
        XCTAssertEqual(StubProtocol.sent.map { $0.request.httpMethod }, ["PUT", "POST"])
        let bodies = try StubProtocol.sent.map {
            try JSONSerialization.jsonObject(with: XCTUnwrap($0.body)) as? [String: String]
        }
        XCTAssertEqual(bodies, [["time_zone": "UTC"], ["opml": "<opml/>"]])
    }
}

/// No text on these screens uses the words they replaced.
final class MixWordingTests: XCTestCase {
    func testNoTextSaysFeedRuleOrPreferences() throws {
        let sources = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("Earbrief")
        let files = [
            "Views/YourMixView.swift", "Views/SettingsView.swift", "Views/SettingsScreens.swift",
            "Views/MixParts.swift", "Models/TopicsModel.swift", "Models/RulesModel.swift",
            "Models/SettingsModels.swift", "Models/FeedLinkModel.swift",
        ]
        let quoted = try NSRegularExpression(pattern: #""(\\.|[^"\\])*""#)
        let banned = try NSRegularExpression(
            pattern: #"\b(feeds?|rss|rules?|preferences?)\b|\b\d{1,2}(:\d\d)?\s?[ap]m\b"#,
            options: .caseInsensitive)
        var scanned = 0
        for file in files {
            let text = try String(contentsOf: sources.appendingPathComponent(file), encoding: .utf8)
            for line in text.components(separatedBy: "\n") where !line.trimmingCharacters(in: .whitespaces).hasPrefix("//") {
                for match in quoted.matches(in: line, range: NSRange(line.startIndex..., in: line)) {
                    let string = String(line[try XCTUnwrap(Range(match.range, in: line))])
                    if string == "\"no-rules\"" { continue }  // the server's status code, not shown
                    scanned += 1
                    XCTAssertNil(
                        banned.firstMatch(in: string, range: NSRange(string.startIndex..., in: string)),
                        "\(file): \(string)")
                }
            }
        }
        XCTAssertGreaterThan(scanned, 40)
    }
}

/// A tap anywhere in a field's box is for the field.
@MainActor
final class BoxedFieldTests: XCTestCase {
    private struct Host: View {
        let singleLine: Bool
        @State private var text = ""

        var body: some View {
            BoxedField(label: "Field", prompt: "Prompt", text: $text, singleLine: singleLine)
                .frame(width: 300)
        }
    }

    func testTheTextViewFillsTheBox() async throws {
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        for singleLine in [false, true] {
            let window = UIWindow(windowScene: scene)
            window.rootViewController = UIHostingController(rootView: Host(singleLine: singleLine))
            window.makeKeyAndVisible()
            addTeardownBlock { @MainActor in window.isHidden = true }
            try await Task.sleep(for: .milliseconds(600))
            func find(_ view: UIView) -> UITextView? {
                (view as? UITextView) ?? view.subviews.lazy.compactMap(find).first
            }
            let field = try XCTUnwrap(find(window))
            let frame = field.convert(field.bounds, to: window)
            XCTAssertGreaterThanOrEqual(frame.height, 44)
            for offset in [-13.0, 0, 13] {
                // The box is 52 high and the editor starts 7 below its top.
                let point = CGPoint(x: frame.midX, y: frame.minY + 19 + offset)
                let hit = try XCTUnwrap(window.hitTest(point, with: nil))
                XCTAssertTrue(hit.isDescendant(of: field), "\(offset) from the centre, single line \(singleLine)")
            }
            window.isHidden = true
        }
    }
}
