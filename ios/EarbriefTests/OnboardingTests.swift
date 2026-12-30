import XCTest
@testable import Earbrief

@MainActor
final class OnboardingTests: XCTestCase {
    private let offline = "Can't reach earbrief. Check your connection."
    private let feed = "https://x.test/feed.xml?t=made-up"

    final class Box {
        var refreshes = 0
        var refreshResult: String?
        var copies: [String] = []
        var live = true
    }

    private func make(
        zone: String = "Europe/London", _ configure: (FakeAPI) -> Void = { _ in }
    ) -> (OnboardingModel, FakeAPI, Box, Heard) {
        let api = FakeAPI()
        api.topicsResult = .success([topic("world", chosen: true), topic("sport"), topic("tech", chosen: true)])
        configure(api)
        let box = Box()
        let heard = Heard()
        let model = OnboardingModel(
            api: api, timeZone: zone, isLive: { box.live }, announce: heard.hear,
            copy: { box.copies.append($0) },
            refresh: {
                box.refreshes += 1
                return box.refreshResult
            })
        return (model, api, box, heard)
    }

    /// At step 2, with the two topics saved.
    private func atApps(
        zone: String = "Europe/London", _ configure: (FakeAPI) -> Void = { _ in }
    ) async -> (OnboardingModel, FakeAPI, Box, Heard) {
        let made = make(zone: zone, configure)
        await made.0.loadTopics()
        await made.0.nextFromTopics()
        XCTAssertEqual(made.0.step, .app)
        return made
    }

    // MARK: step 1

    func testStartsAtTopicsWithServerTicks() async {
        let (model, _, _, _) = make()
        XCTAssertEqual(model.step, .topics)
        await model.loadTopics()
        XCTAssertEqual(model.chosenTopics.map(\.key), ["world", "tech"])
    }

    func testTheButtonSaysHowManyAreTicked() async {
        let (model, api, _, _) = make { $0.topicsResult = .success([topic("world"), topic("sport")]) }
        await model.loadTopics()
        XCTAssertEqual(model.continueTitle, "Pick at least one")
        XCTAssertFalse(model.canContinue)
        await model.nextFromTopics()
        XCTAssertEqual(model.step, .topics)
        XCTAssertTrue(api.setTopicsSent.isEmpty)
        model.toggle("sport")
        XCTAssertEqual(model.continueTitle, "Continue with 1 topic")
        XCTAssertTrue(model.canContinue)
        model.toggle("world")
        XCTAssertEqual(model.continueTitle, "Continue with 2 topics")
        XCTAssertEqual(model.chosenTopics.map(\.key), ["world", "sport"], "the server's order, not the taps'")
    }

    func testContinueSavesOnceInTheServersOrderHoweverOftenTapped() async {
        let held = Held()
        let (model, api, _, _) = make()
        await model.loadTopics()
        model.toggle("sport")
        api.setTopicsHook = { await held.wait() }
        let first = Task { await model.nextFromTopics() }
        await held.reached(1)
        XCTAssertFalse(model.canContinue)
        await model.nextFromTopics()
        held.release()
        await first.value
        XCTAssertEqual(api.setTopicsSent, [["world", "sport", "tech"]])
        XCTAssertEqual(model.step, .app)
    }

    func testARefusedSaveStaysWithItsSentence() async {
        for (error, sentence) in [
            (APIError.invalid("no_topics"), "Pick at least one topic."), (.transport, offline),
        ] {
            let (model, _, _, heard) = make { $0.setTopicsResult = .failure(error) }
            await model.loadTopics()
            await model.nextFromTopics()
            XCTAssertEqual(model.step, .topics)
            XCTAssertEqual(model.shownMessage, sentence)
            XCTAssertEqual(heard.sentences, [sentence])
            model.toggle("sport")
            XCTAssertNil(model.shownMessage)
        }
    }

    func testTopicsAreReadOnceSoTicksAreKept() async {
        let (model, _, _, _) = make()
        await model.loadTopics()
        model.toggle("sport")
        await model.loadTopics()
        XCTAssertEqual(model.chosenTopics.map(\.key), ["world", "sport", "tech"])
    }

    func testAFailedTopicsReadIsAnnounced() async {
        let (model, _, _, heard) = make { $0.topicsResult = .failure(APIError.transport) }
        await model.loadTopics()
        XCTAssertEqual(heard.sentences, [offline])
        XCTAssertFalse(model.canContinue)
    }

    func testASaveReplyAfterTheLoginEndedChangesNothing() async {
        let held = Held()
        let (model, api, box, heard) = make()
        await model.loadTopics()
        api.setTopicsHook = { await held.wait() }
        let first = Task { await model.nextFromTopics() }
        await held.reached(1)
        box.live = false
        held.release()
        await first.value
        XCTAssertEqual(model.step, .topics)
        XCTAssertTrue(heard.sentences.isEmpty)
    }

    // MARK: step 2

    func testStartsOnInThisAppAndSendsTheWordsAndZoneOnly() async {
        let (model, api, box, _) = await atApps()
        XCTAssertEqual(model.app, .inThisApp)
        model.want = "football"
        await model.makeEpisode()
        XCTAssertEqual(api.aboutSent, [.init(want: "football", dontWant: "", opml: nil, timeZone: "Europe/London")])
        XCTAssertEqual(box.refreshes, 1, "me() now says started, which shows Today")
        XCTAssertTrue(model.isStarted)
        XCTAssertNil(model.feedURL)
        XCTAssertTrue(box.copies.isEmpty)
    }

    func testTextIsCutToTwoThousandCharacters() async {
        let (model, api, _, _) = await atApps()
        model.want = String(repeating: "a", count: 2500)
        await model.makeEpisode()
        XCTAssertEqual(api.aboutSent.first?.want.count, 2000)
    }

    func testMakeSendsOnceHoweverOftenTapped() async {
        let held = Held()
        let (model, api, _, _) = await atApps()
        api.aboutHook = { await held.wait() }
        let first = Task { await model.makeEpisode() }
        await held.reached(1)
        XCTAssertTrue(model.isWorking)
        await model.makeEpisode()
        model.back()
        XCTAssertEqual(model.step, .app, "no going back while it is being sent")
        held.release()
        await first.value
        XCTAssertEqual(api.aboutSent.count, 1)
    }

    func testBackGoesToTheTopicsWithTheTicksKept() async {
        let (model, _, _, _) = await atApps()
        model.back()
        XCTAssertEqual(model.step, .topics)
        XCTAssertEqual(model.chosenTopics.map(\.key), ["world", "tech"])
    }

    func testGMTIsNotAZoneSignUpOffers() async {
        XCTAssertEqual(make(zone: "GMT").0.timeZone, "UTC")
        XCTAssertEqual(make(zone: "Asia/Tokyo").0.timeZone, "Asia/Tokyo")
        XCTAssertFalse(ZoneName.all(with: nil).contains("GMT"))
    }

    func testEachOtherChoiceReachesConnectWithItsOwnLink() async {
        let cases: [(PodcastApp, String?)] = [
            (.applePodcasts, "podcast://x.test/feed.xml?t=made-up"),
            (.overcast, "overcast://x-callback-url/add?url=https%3A%2F%2Fx.test%2Ffeed.xml%3Ft%3Dmade-up"),
            (.pocketCasts, "pktc://subscribe/x.test/feed.xml?t=made-up"),
            (.another, nil),
        ]
        for (app, url) in cases {
            let (model, _, box, _) = await atApps { $0.aboutResult = .success(feed) }
            model.app = app
            await model.makeEpisode()
            XCTAssertEqual(model.step, .connect, app.name)
            XCTAssertEqual(model.feedURL, feed)
            XCTAssertEqual(model.appURL?.absoluteString, url, app.name)
            XCTAssertEqual(box.copies, app == .another ? [feed] : [], app.name)
            XCTAssertEqual(box.refreshes, 0)
        }
    }

    func testCopyingSaysSo() async {
        let (model, _, box, heard) = await atApps { $0.aboutResult = .success(feed) }
        model.app = .overcast
        await model.makeEpisode()
        model.copyLink()
        XCTAssertEqual(box.copies, [feed])
        XCTAssertEqual(heard.sentences.last, "Copied.")
    }

    func testAnAppThatWontOpenSaysSo() async {
        let (model, _, _, heard) = await atApps { $0.aboutResult = .success(feed) }
        model.app = .pocketCasts
        await model.makeEpisode()
        model.openFailed()
        XCTAssertEqual(model.message, "Couldn't open Pocket Casts. Copy the link and add it there yourself.")
        XCTAssertEqual(heard.sentences.last, model.message)
    }

    /// EI-11: the server may serve no private link.
    func testANullFeedURLStillReachesConnectWithNothingToCopy() async {
        for app in [PodcastApp.overcast, .another] {
            let (model, _, box, _) = await atApps { $0.aboutResult = .success(nil) }
            model.app = app
            await model.makeEpisode()
            XCTAssertEqual(model.step, .connect)
            XCTAssertNil(model.feedURL)
            XCTAssertNil(model.appURL)
            model.copyLink()
            XCTAssertTrue(box.copies.isEmpty)
        }
    }

    func testEveryRefusal() async {
        let cases: [(APIError, OnboardingModel.Step, String)] = [
            (.conflict("topics_needed"), .topics, "Pick at least one topic."),
            (.invalid("time_zone"), .app, "Pick your time zone from the list."),
            (.invalid("want"), .topics, "That's too long. Shorten it and try again."),
            (.invalid(nil), .topics, "That's too long. Shorten it and try again."),
            (.rateLimited, .app, "Too many tries. Wait an hour and try again."),
            (.transport, .app, offline),
            (.notFound, .app, "Something went wrong. Try again."),
        ]
        for (error, step, sentence) in cases {
            let (model, _, box, heard) = await atApps { $0.aboutResult = .failure(error) }
            await model.makeEpisode()
            XCTAssertEqual(model.step, step, "\(error)")
            XCTAssertEqual(model.shownMessage, sentence, "\(error)")
            XCTAssertEqual(heard.sentences.last, sentence, "\(error)")
            XCTAssertEqual(box.refreshes, 0)
            XCTAssertFalse(model.isStarted)
        }
    }

    func testAlreadyStartedReadsMeAndDoesNotSendAgain() async {
        let (model, api, box, _) = await atApps { $0.aboutResult = .failure(APIError.conflict("already_started")) }
        box.refreshResult = offline
        await model.makeEpisode()
        XCTAssertEqual(box.refreshes, 1)
        XCTAssertEqual(model.shownMessage, offline)
        XCTAssertTrue(model.isStarted)
        model.back()
        XCTAssertEqual(model.step, .app)
        box.refreshResult = nil
        await model.makeEpisode()
        XCTAssertEqual(box.refreshes, 2)
        XCTAssertEqual(api.aboutSent.count, 1)
        XCTAssertNil(model.shownMessage)
    }

    func testFinishReadsMe() async {
        let (model, _, box, _) = make()
        await model.finish()
        XCTAssertEqual(box.refreshes, 1)
    }

    /// EI-4: a reply for a login that has ended says and keeps nothing.
    func testALateReplyAfterTheLoginEndedChangesNothing() async {
        let replies: [Result<String?, Error>] = [
            .success(feed), .failure(APIError.conflict("already_started")),
            .failure(APIError.conflict("topics_needed")), .failure(APIError.invalid("time_zone")),
            .failure(APIError.transport),
        ]
        for reply in replies {
            for app in [PodcastApp.inThisApp, .another] {
                let held = Held()
                let (model, api, box, heard) = await atApps { $0.aboutResult = reply }
                model.app = app
                api.aboutHook = { await held.wait() }
                let first = Task { await model.makeEpisode() }
                await held.reached(1)
                box.live = false
                held.release()
                await first.value
                XCTAssertEqual(model.step, .app)
                XCTAssertNil(model.feedURL)
                XCTAssertNil(model.message)
                XCTAssertTrue(box.copies.isEmpty)
                XCTAssertEqual(box.refreshes, 0)
                XCTAssertTrue(heard.sentences.isEmpty)
            }
        }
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
