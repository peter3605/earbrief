import XCTest
@testable import Earbrief

/// Tester-added checks for EAR-B27b.
final class TesterSubscribeLinksTests: XCTestCase {
    /// Vectors from `onboarding.app_links` (Python) for URLs with reserved characters.
    func testMorePythonVectors() {
        let cases: [(String, [String])] = [
            ("https://h.test:8443/f/a~b+c%20d&e=f.xml?t=Zz09_-", [
                "podcast://h.test:8443/f/a~b+c%20d&e=f.xml?t=Zz09_-",
                "overcast://x-callback-url/add?url=https%3A%2F%2Fh.test%3A8443%2Ff%2Fa~b%2Bc%2520d%26e%3Df.xml%3Ft%3DZz09_-",
                "pktc://subscribe/h.test:8443/f/a~b+c%20d&e=f.xml?t=Zz09_-",
            ]),
            ("http://earbrief.peterho.dev/feed/AbC-_9.xml", [
                "podcast://earbrief.peterho.dev/feed/AbC-_9.xml",
                "overcast://x-callback-url/add?url=http%3A%2F%2Fearbrief.peterho.dev%2Ffeed%2FAbC-_9.xml",
                "pktc://subscribe/earbrief.peterho.dev/feed/AbC-_9.xml",
            ]),
        ]
        for (feed, expected) in cases {
            let links = SubscribeLinks.make(feedURL: feed)
            XCTAssertEqual(links.map(\.name), ["Apple Podcasts", "Overcast", "Pocket Casts"])
            XCTAssertEqual(links.map(\.url.absoluteString), expected, feed)
        }
    }

    /// Python's quote(url, safe="") leaves no sub-delims or non-ASCII as they are.
    func testOvercastEncodesEverySafeCharacter() {
        let links = SubscribeLinks.make(feedURL: "https://x.test/\u{e9} !*'()@$,;")
        XCTAssertEqual(
            links.first { $0.name == "Overcast" }?.url.absoluteString,
            "overcast://x-callback-url/add?url=https%3A%2F%2Fx.test%2F%C3%A9%20%21%2A%27%28%29%40%24%2C%3B")
    }
}

@MainActor
final class TesterOnboardingTests: XCTestCase {
    func me(started: Bool) -> Me {
        Me(email: "a@x.test", status: "active", appleLinked: false,
           listener: ListenerInfo(name: "A", started: started, timeZone: "UTC"))
    }

    /// EI-11: a null feed_url still finishes onboarding, and "Go to my episodes" shows home.
    func testNullFeedURLFinishesOnboardingThroughToHome() async {
        let api = FakeAPI()
        api.meResult = .success(me(started: false))
        api.topicsResult = .success([topic("world", chosen: true)])
        api.aboutResult = .success(nil)
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        XCTAssertEqual(AppRoute.for(auth.state), .onboarding)
        let model = OnboardingModel(api: api, timeZone: "UTC") { await auth.refresh() }
        await model.loadTopics()
        await model.nextFromTopics()
        await model.nextFromAbout()
        XCTAssertEqual(model.step, .subscribe)
        XCTAssertNil(model.feedURL)
        model.doneSubscribing()
        XCTAssertEqual(model.step, .firstEpisode)
        api.meResult = .success(me(started: true))
        await model.finish()
        XCTAssertEqual(AppRoute.for(auth.state), .home)
    }

    func testAlreadyStartedShowsHomeThroughTheRealAuthModel() async {
        let api = FakeAPI()
        api.meResult = .success(me(started: false))
        api.aboutResult = .failure(APIError.conflict("already_started"))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        let model = OnboardingModel(api: api, timeZone: "UTC") { await auth.refresh() }
        api.meResult = .success(me(started: true))
        await model.nextFromAbout()
        XCTAssertEqual(AppRoute.for(auth.state), .home)
        XCTAssertNil(model.message)
    }

    func testLatin1FileIsRejectedAndReplacesAnEarlierGoodOne() async {
        let api = FakeAPI()
        let model = OnboardingModel(api: api, timeZone: "UTC") { nil }
        model.useOPML(data: Data("<opml/>".utf8), name: "good.opml")
        XCTAssertEqual(model.opmlText, "<opml/>")
        model.useOPML(data: Data([0x63, 0x61, 0x66, 0xE9]), name: "latin1.opml")
        XCTAssertNil(model.opmlText)
        XCTAssertEqual(model.shownMessage, OnboardingModel.badFile)
        XCTAssertTrue(api.aboutSent.isEmpty)
        await model.nextFromAbout()
        XCTAssertEqual(api.aboutSent.count, 1)
        XCTAssertNil(api.aboutSent[0].opml, "the rejected file is never sent")
    }

    func testOversizedValidUTF8IsRejectedByBytesNotCharacters() {
        // 500,001 two-byte characters: under 1,000,000 characters, over 1,000,000 bytes.
        let model = OnboardingModel(api: FakeAPI(), timeZone: "UTC") { nil }
        model.useOPML(data: Data(String(repeating: "\u{e9}", count: 500_001).utf8), name: "big.opml")
        XCTAssertNil(model.opmlText)
        XCTAssertEqual(model.shownMessage, OnboardingModel.badFile)
    }

    func testTopicsTabWithNoneTickedMakesNoCall() async {
        let api = FakeAPI()
        api.topicsResult = .success([topic("world", chosen: true)])
        let model = TopicsModel(api: api)
        await model.load()
        model.toggle("world")
        XCTAssertFalse(model.canSave)
        let ok = await model.save(successMessage: "Saved.")
        XCTAssertFalse(ok)
        XCTAssertTrue(api.setTopicsSent.isEmpty)
        XCTAssertEqual(model.message, "Pick at least one topic.")
    }

    func testEpisodesErrorShowsSentenceAndNoEmptySentence() async {
        let api = FakeAPI()
        api.episodesResult = .failure(APIError.transport)
        let model = EpisodesModel(api: api)
        await model.load()
        XCTAssertEqual(model.message, "Can't reach earbrief. Check your connection.")
        XCTAssertNil(model.emptyMessage)
    }

    func testFeedLinkLinksAreTheSubscribeLinks() async {
        let api = FakeAPI()
        let feed = "https://earbrief.example.test/feed.xml?t=abc_-D"
        api.newFeedLinkResult = .success(feed)
        let model = FeedLinkModel(api: api)
        model.ask()
        await model.confirm()
        XCTAssertEqual(api.newFeedLinkCalls, 1)
        XCTAssertEqual(model.links.map(\.url), SubscribeLinks.make(feedURL: feed).map(\.url))
        XCTAssertNil(model.message)
    }

    func testRuleToggleRevertsInTheRightGroup() async {
        let api = FakeAPI()
        api.rulesResults = [.success([ruleGroup(id: 7, rules: [(0, true)]), ruleGroup(id: 3, rules: [(0, false), (2, true)])])]
        api.setRuleResult = .failure(APIError.rateLimited)
        let model = RulesModel(api: api)
        await model.load()
        await model.toggle(preferenceID: 3, index: 2)
        XCTAssertEqual(model.groups[1].rules.map(\.active), [false, true])
        XCTAssertEqual(model.groups[0].rules.map(\.active), [true])
        XCTAssertEqual(model.message, "Too many tries. Wait an hour and try again.")
    }

    func testReloadAfterAddKeepsTheAddSentence() async {
        let api = FakeAPI()
        api.rulesResults = [.success([]), .success([ruleGroup()])]
        api.addRuleResult = .success(RuleAdded(status: "unparsed", preferenceID: 1, ruleCount: 0))
        let model = RulesModel(api: api)
        await model.load()
        model.draft = "skip sport"
        await model.add()
        XCTAssertEqual(api.rulesCalls, 2)
        XCTAssertEqual(model.groups.count, 1)
        XCTAssertEqual(model.message, "Saved. It will be read again later.")
    }
}

@MainActor
final class TesterFirstEpisodeTests: XCTestCase {
    final class Clock { var t = Date(timeIntervalSince1970: 0); var seen: [String?] = []; weak var model: FirstEpisodeModel? }

    /// The limit is wall-clock time from the injected clock, not a count of polls.
    func testLimitFollowsTheClock() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [.success(FirstEpisodeState(state: "queued", message: "m"))]
        let clock = Clock()
        let model = FirstEpisodeModel(api: api, sleep: { _ in clock.t += 400 }, now: { clock.t })
        await model.run()
        XCTAssertEqual(api.firstEpisodeCalls, 3, "calls at 0, 400 and 800 s; none at 1200 s")
    }

    func testQueuedThenRunningKeepsPollingAndShowsEachServerMessage() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [
            .success(FirstEpisodeState(state: "queued", message: "one")),
            .success(FirstEpisodeState(state: "running", message: "two")),
            .success(FirstEpisodeState(state: "later", message: "three")),
        ]
        let clock = Clock()
        let model = FirstEpisodeModel(
            api: api, sleep: { _ in clock.seen.append(clock.model?.message); clock.t += 10 }, now: { clock.t })
        clock.model = model
        await model.run()
        XCTAssertEqual(clock.seen, ["one", "two"])
        XCTAssertEqual(model.message, "three")
        XCTAssertEqual(api.firstEpisodeCalls, 3)
    }
}

/// Fix round 1: each test here fails against the code before the fix.
@MainActor
final class TesterB27bRound1Tests: XCTestCase {
    let offline = "Can't reach earbrief. Check your connection."

    func me(started: Bool) -> Me {
        Me(email: "a@x.test", status: "active", appleLinked: false,
           listener: ListenerInfo(name: "A", started: started, timeZone: "UTC"))
    }

    // MARK: refresh() returns its sentence and onboarding shows it

    func testRealRefreshReturnsTheSentenceAndKeepsTheState() async {
        let api = FakeAPI()
        api.meResult = .success(me(started: false))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        api.meResult = .failure(APIError.transport)
        let failed = await auth.refresh()
        XCTAssertEqual(failed, offline)
        XCTAssertEqual(auth.state, .signedIn(me(started: false)))
        api.meResult = .success(me(started: true))
        let ok = await auth.refresh()
        XCTAssertNil(ok)
        XCTAssertEqual(AppRoute.for(auth.state), .home)
    }

    func testGoToMyEpisodesOfflineShowsTheSentenceOnTheFirstEpisodeScreen() async {
        let api = FakeAPI()
        api.meResult = .success(me(started: false))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        let model = OnboardingModel(api: api, timeZone: "UTC") { await auth.refresh() }
        model.doneSubscribing()
        XCTAssertNil(model.message)
        api.meResult = .failure(APIError.transport)
        await model.finish()
        XCTAssertEqual(model.step, .firstEpisode)
        XCTAssertEqual(model.message, offline, "FirstEpisodeView shows model.message")
        XCTAssertEqual(AppRoute.for(auth.state), .onboarding)
        api.meResult = .success(me(started: true))
        await model.finish()
        XCTAssertNil(model.message, "a later success clears it")
        XCTAssertEqual(AppRoute.for(auth.state), .home)
    }

    func testAlreadyStartedOfflineShowsTheSentenceOnTheAboutScreen() async {
        let api = FakeAPI()
        api.meResult = .success(me(started: false))
        api.aboutResult = .failure(APIError.conflict("already_started"))
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.start()
        let model = OnboardingModel(api: api, timeZone: "UTC") { await auth.refresh() }
        api.meResult = .failure(APIError.transport)
        await model.nextFromAbout()
        XCTAssertEqual(model.message, offline)
        XCTAssertEqual(model.shownMessage, offline)
        XCTAssertEqual(AppRoute.for(auth.state), .onboarding)
    }

    // MARK: a failed toggle reverts the rule found again by id and index

    func testRevertAfterAReloadDoesNotFlipTheNewGroupAtIndexZero() async {
        let api = FakeAPI()
        api.rulesResults = [.success([ruleGroup(id: 1, rules: [(0, true), (1, false)])])]
        let model = RulesModel(api: api)
        await model.load()
        api.setRuleResult = .failure(APIError.transport)
        api.setRuleHook = {
            api.rulesResults = [.success([
                ruleGroup(id: 2, rules: [(0, false)]),
                ruleGroup(id: 1, rules: [(0, false), (1, false)]),
            ])]
            api.rulesCalls = 0
            await model.load()
        }
        await model.toggle(preferenceID: 1, index: 0)
        XCTAssertEqual(model.groups.map(\.id), [2, 1])
        XCTAssertFalse(model.groups[0].rules[0].active, "the new group at index 0 is untouched")
        XCTAssertTrue(model.groups[1].rules[0].active, "rule 1/0 is reverted")
        XCTAssertEqual(model.message, offline)
    }

    func testRevertAfterAReloadThatDroppedTheGroupChangesNothing() async {
        let api = FakeAPI()
        api.rulesResults = [.success([ruleGroup(id: 1, rules: [(0, true)])])]
        let model = RulesModel(api: api)
        await model.load()
        api.setRuleResult = .failure(APIError.transport)
        api.setRuleHook = {
            api.rulesResults = [.success([ruleGroup(id: 2, rules: [(0, false)])])]
            api.rulesCalls = 0
            await model.load()
        }
        await model.toggle(preferenceID: 1, index: 0)
        XCTAssertEqual(model.groups.map(\.id), [2])
        XCTAssertFalse(model.groups[0].rules[0].active)
        XCTAssertEqual(model.message, offline)
    }

    /// Before the fix this indexed rules[1] of a one-rule group and trapped.
    func testRevertAfterAReloadWithAShorterGroupAtIndexZeroDoesNotTrap() async {
        let api = FakeAPI()
        api.rulesResults = [.success([ruleGroup(id: 1, rules: [(0, true), (1, false)])])]
        let model = RulesModel(api: api)
        await model.load()
        api.setRuleResult = .failure(APIError.transport)
        api.setRuleHook = {
            api.rulesResults = [.success([
                ruleGroup(id: 2, rules: [(0, true)]),
                ruleGroup(id: 1, rules: [(0, true), (1, true)]),
            ])]
            api.rulesCalls = 0
            await model.load()
        }
        await model.toggle(preferenceID: 1, index: 1)
        XCTAssertTrue(model.groups[0].rules[0].active)
        XCTAssertFalse(model.groups[1].rules[1].active, "rule 1/1 is reverted")
        XCTAssertEqual(model.message, offline)
    }

    // MARK: first-episode polling survives transport errors only

    final class Clock { var t = Date(timeIntervalSince1970: 0); var seen: [String?] = []; weak var model: FirstEpisodeModel? }

    func poller(_ api: FakeAPI, _ clock: Clock) -> FirstEpisodeModel {
        let model = FirstEpisodeModel(
            api: api, sleep: { _ in clock.seen.append(clock.model?.error); clock.t += 10 }, now: { clock.t })
        clock.model = model
        return model
    }

    func testTransportSentenceShowsWhileItKeepsPolling() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [
            .failure(APIError.transport), .failure(APIError.transport),
            .success(FirstEpisodeState(state: "published", message: "ready")),
        ]
        let clock = Clock()
        let model = poller(api, clock)
        await model.run()
        XCTAssertEqual(clock.seen, [offline, offline])
        XCTAssertEqual(api.firstEpisodeCalls, 3)
        XCTAssertNil(model.error)
        XCTAssertEqual(model.message, "ready")
    }

    func testTransportErrorsForeverStillStopAtFifteenMinutes() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [.failure(APIError.transport)]
        let clock = Clock()
        let model = poller(api, clock)
        await model.run()
        XCTAssertEqual(api.firstEpisodeCalls, 91)
        XCTAssertEqual(clock.t.timeIntervalSince1970, 910)
        XCTAssertEqual(model.error, offline)
    }

    func testANonTransportErrorAfterARetryStops() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [
            .failure(APIError.transport), .failure(APIError.rateLimited),
            .success(FirstEpisodeState(state: "published", message: "ready")),
        ]
        let model = poller(api, Clock())
        await model.run()
        XCTAssertEqual(api.firstEpisodeCalls, 2)
        XCTAssertEqual(model.error, "Too many tries. Wait an hour and try again.")
    }
}
