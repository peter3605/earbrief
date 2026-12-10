import XCTest
@testable import Earbrief

@MainActor
final class OnboardingTests: XCTestCase {
    func make(_ configure: (FakeAPI) -> Void = { _ in }) -> (OnboardingModel, FakeAPI, Box) {
        let api = FakeAPI()
        api.topicsResult = .success([topic("world", chosen: true), topic("sport"), topic("tech", chosen: true)])
        configure(api)
        let box = Box()
        let model = OnboardingModel(api: api, timeZone: "Europe/London") { box.refreshes += 1; return box.refreshResult }
        return (model, api, box)
    }

    final class Box { var refreshes = 0; var refreshResult: String? }

    func testStartsAtTopicsWithServerTicks() async {
        let (model, _, _) = make()
        XCTAssertEqual(model.step, .topics)
        await model.loadTopics()
        XCTAssertEqual(model.topics.chosen, ["world", "tech"])
    }

    func testNextWithNoneTickedIsNotPossible() async {
        let (model, api, _) = make { $0.topicsResult = .success([topic("world"), topic("sport")]) }
        await model.loadTopics()
        XCTAssertFalse(model.topics.canSave)
        await model.nextFromTopics()
        XCTAssertEqual(model.step, .topics)
        XCTAssertTrue(api.setTopicsSent.isEmpty)
    }

    func testTopicsSuccessGoesToAboutSendingTickedKeysInOrder() async {
        let (model, api, _) = make()
        await model.loadTopics()
        await model.nextFromTopics()
        XCTAssertEqual(model.step, .about)
        XCTAssertEqual(api.setTopicsSent, [["world", "tech"]])
    }

    func testNoTopicsShowsItsSentence() async {
        let (model, _, _) = make { $0.setTopicsResult = .failure(APIError.invalid("no_topics")) }
        await model.loadTopics()
        await model.nextFromTopics()
        XCTAssertEqual(model.step, .topics)
        XCTAssertEqual(model.shownMessage, "Pick at least one topic.")
    }

    func testAboutSendsTypedTextOPMLAndZoneAndKeepsFeedURL() async {
        let (model, api, _) = make { $0.aboutResult = .success("https://x.test/feed.xml?t=a") }
        model.want = "football"
        model.dontWant = "gossip"
        model.useOPML(data: Data("<opml/>".utf8), name: "subs.opml")
        await model.nextFromAbout()
        XCTAssertEqual(api.aboutSent, [.init(want: "football", dontWant: "gossip", opml: "<opml/>", timeZone: "Europe/London")])
        XCTAssertEqual(model.step, .subscribe)
        XCTAssertEqual(model.feedURL, "https://x.test/feed.xml?t=a")
    }

    func testAboutWithNullFeedURLStillGoesToSubscribe() async {
        let (model, _, _) = make { $0.aboutResult = .success(nil) }
        await model.nextFromAbout()
        XCTAssertEqual(model.step, .subscribe)
        XCTAssertNil(model.feedURL)
        model.doneSubscribing()
        XCTAssertEqual(model.step, .firstEpisode)
    }

    func testTextIsTrimmedToTwoThousandCharacters() async {
        let (model, api, _) = make()
        model.want = String(repeating: "a", count: 2500)
        await model.nextFromAbout()
        XCTAssertEqual(api.aboutSent.first?.want.count, 2000)
    }

    func testAboutErrors() async {
        let cases: [(APIError, String)] = [
            (.invalid("time_zone"), "Pick your time zone from the list."),
            (.invalid("opml"), "That file can't be read. Export your podcasts as OPML and try again."),
            (.invalid("want"), "That's too long. Shorten it and try again."),
            (.invalid(nil), "That's too long. Shorten it and try again."),
            (.rateLimited, "Too many tries. Wait an hour and try again."),
            (.transport, "Can't reach earbrief. Check your connection."),
        ]
        for (error, sentence) in cases {
            let (model, _, _) = make { $0.aboutResult = .failure(error) }
            await model.nextFromAbout()
            XCTAssertEqual(model.shownMessage, sentence)
            XCTAssertEqual(model.step, .topics, "stays where it was: \(error)")
        }
    }

    func testTopicsNeededReturnsToTopics() async {
        let (model, _, _) = make { $0.aboutResult = .failure(APIError.conflict("topics_needed")) }
        await model.loadTopics()
        await model.nextFromTopics()
        XCTAssertEqual(model.step, .about)
        await model.nextFromAbout()
        XCTAssertEqual(model.step, .topics)
        XCTAssertEqual(model.shownMessage, "Pick at least one topic.")
    }

    func testAlreadyStartedRefreshes() async {
        let (model, _, box) = make { $0.aboutResult = .failure(APIError.conflict("already_started")) }
        await model.nextFromAbout()
        XCTAssertEqual(box.refreshes, 1)
    }

    func testFailedRefreshShowsItsSentence() async {
        let (model, _, box) = make { $0.aboutResult = .failure(APIError.conflict("already_started")) }
        box.refreshResult = "Can't reach earbrief. Check your connection."
        await model.nextFromAbout()
        XCTAssertEqual(model.shownMessage, "Can't reach earbrief. Check your connection.")
        await model.finish()
        XCTAssertEqual(model.shownMessage, "Can't reach earbrief. Check your connection.")
    }

    func testFinishRefreshes() async {
        let (model, _, box) = make()
        await model.finish()
        XCTAssertEqual(box.refreshes, 1)
    }

    func testBadOPMLFilesAreRejectedWithoutACall() async {
        let (model, api, _) = make()
        model.useOPML(data: Data([0xFF, 0xFE, 0x00, 0xC3, 0x28]), name: "a.opml")
        XCTAssertNil(model.opmlText)
        XCTAssertEqual(model.shownMessage, OnboardingModel.badFile)
        model.useOPML(data: Data(repeating: 0x61, count: 1_000_001), name: "b.opml")
        XCTAssertNil(model.opmlText)
        XCTAssertEqual(model.shownMessage, OnboardingModel.badFile)
        model.useOPML(data: Data(repeating: 0x61, count: 1_000_000), name: "c.opml")
        XCTAssertNotNil(model.opmlText)
        XCTAssertTrue(api.aboutSent.isEmpty)
    }
}

final class SubscribeLinksTests: XCTestCase {
    func testMatchesThePythonVectors() {
        let links = SubscribeLinks.make(feedURL: "https://earbrief.example.test/feed.xml?t=abc_-D")
        XCTAssertEqual(links.map(\.name), ["Apple Podcasts", "Overcast", "Pocket Casts"])
        XCTAssertEqual(links.map(\.url.absoluteString), [
            "podcast://earbrief.example.test/feed.xml?t=abc_-D",
            "overcast://x-callback-url/add?url=https%3A%2F%2Fearbrief.example.test%2Ffeed.xml%3Ft%3Dabc_-D",
            "pktc://subscribe/earbrief.example.test/feed.xml?t=abc_-D",
        ])
    }
}

@MainActor
final class FirstEpisodeTests: XCTestCase {
    final class Clock { var t = Date(timeIntervalSince1970: 1_000_000); var sleeps = 0 }

    func state(_ s: String, _ m: String = "msg") -> Result<FirstEpisodeState, Error> {
        .success(FirstEpisodeState(state: s, message: m))
    }

    func make(_ api: FakeAPI, _ clock: Clock, onSleep: @escaping @MainActor () -> Void = {}) -> FirstEpisodeModel {
        FirstEpisodeModel(
            api: api,
            sleep: { d in
                XCTAssertEqual(d, .seconds(10))
                clock.sleeps += 1
                clock.t += 10
                onSleep()
                try Task.checkCancellation()
            },
            now: { clock.t })
    }

    func testPollsWhileQueuedOrRunningThenStopsWhenStateChanges() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [state("queued", "waiting"), state("running", "building"), state("published", "ready")]
        let clock = Clock()
        let model = make(api, clock)
        await model.run()
        XCTAssertEqual(api.firstEpisodeCalls, 3)
        XCTAssertEqual(clock.sleeps, 2)
        XCTAssertEqual(model.state, "published")
        XCTAssertEqual(model.message, "ready")
    }

    func testStopsAfterFifteenMinutes() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [state("running")]
        let clock = Clock()
        await make(api, clock).run()
        XCTAssertEqual(api.firstEpisodeCalls, 91)
        XCTAssertEqual(clock.t.timeIntervalSince1970, 1_000_000 + 910)
    }

    func testTransportErrorRetriesOnTheNextTickOtherErrorsStop() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [.failure(APIError.transport), state("queued", "wait"), state("published", "ready")]
        let clock = Clock()
        let model = make(api, clock)
        await model.run()
        XCTAssertEqual(api.firstEpisodeCalls, 3)
        XCTAssertNil(model.error)
        XCTAssertEqual(model.state, "published")

        let api2 = FakeAPI()
        api2.firstEpisodeResults = [.failure(APIError.unauthorized("invalid_token")), state("published")]
        let model2 = make(api2, Clock())
        await model2.run()
        XCTAssertEqual(api2.firstEpisodeCalls, 1)
        XCTAssertNotNil(model2.error)
    }

    func testStopsWhenTheScreenGoesAway() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [state("running")]
        let clock = Clock()
        var task: Task<Void, Never>?
        let model = make(api, clock) { task?.cancel() }
        task = Task { await model.run() }
        await task?.value
        XCTAssertEqual(api.firstEpisodeCalls, 1)
    }

    func testOtherStatesCallOnce() async {
        for s in ["none", "published", "later"] {
            let api = FakeAPI()
            api.firstEpisodeResults = [state(s, "server says \(s)")]
            let clock = Clock()
            let model = make(api, clock)
            await model.run()
            XCTAssertEqual(api.firstEpisodeCalls, 1, s)
            XCTAssertEqual(clock.sleeps, 0, s)
            XCTAssertEqual(model.message, "server says \(s)")
        }
    }

    func testAnErrorStopsPollingWithASentence() async {
        let api = FakeAPI()
        api.firstEpisodeResults = [.failure(APIError.rateLimited)]
        let model = make(api, Clock())
        await model.run()
        XCTAssertEqual(api.firstEpisodeCalls, 1)
        XCTAssertEqual(model.error, "Too many tries. Wait an hour and try again.")
    }
}
