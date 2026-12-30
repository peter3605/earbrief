import AuthenticationServices
import XCTest
@testable import Earbrief

@MainActor
final class HomeTests: XCTestCase {
    func testEmptyEpisodeList() async {
        let api = FakeAPI()
        let model = EpisodesModel(api: api)
        XCTAssertNil(model.emptyMessage)
        await model.load()
        XCTAssertEqual(model.emptyMessage, "No episodes yet. Your first one will appear here when it’s ready.")
        api.episodesResult = .success([Episode(id: 1, date: "2026-12-05", title: "T", durationSeconds: nil)])
        await model.load()
        XCTAssertNil(model.emptyMessage)
        XCTAssertEqual(model.episodes.count, 1)
    }

    func testTopicsSaveAndNoTopics() async {
        let api = FakeAPI()
        api.topicsResult = .success([topic("world", chosen: true), topic("sport")])
        let model = TopicsModel(api: api)
        await model.load()
        model.toggle("sport")
        await model.save()
        XCTAssertEqual(api.setTopicsSent, [["world", "sport"]])
        XCTAssertNil(model.message)
        api.setTopicsResult = .failure(APIError.invalid("no_topics"))
        await model.save()
        XCTAssertEqual(model.message, "Pick at least one topic.")
    }

    func testAddRuleReplies() async {
        let cases: [(Result<RuleAdded, Error>, String)] = [
            (.success(RuleAdded(status: "saved", preferenceID: 1, ruleCount: 3)), "Added."),
            (.success(RuleAdded(status: "no-rules", preferenceID: 1, ruleCount: 0)), "Saved your words, but we couldn't turn them into a change. Try saying it another way."),
            (.success(RuleAdded(status: "unparsed", preferenceID: 1, ruleCount: 0)), "Saved your words, but we couldn't turn them into a change. Try saying it another way."),
            (.failure(APIError.invalid("empty")), "Type something first."),
            (.failure(APIError.invalid("too_long")), "That's too long. Shorten it and try again."),
            (.failure(APIError.rateLimited), "Too many tries. Wait an hour and try again."),
        ]
        for (result, sentence) in cases {
            let api = FakeAPI()
            api.addRuleResult = result
            let model = RulesModel(api: api)
            model.draft = "  skip sport  "
            await model.add()
            XCTAssertEqual(model.message, sentence)
            XCTAssertEqual(api.addRuleSent, ["skip sport"])
        }
    }

    func testReloadAfterAddOnlyOnSuccess() async {
        let api = FakeAPI()
        api.rulesResults = [.success([]), .success([ruleGroup()])]
        api.addRuleResult = .success(RuleAdded(status: "saved", preferenceID: 1, ruleCount: 2))
        let model = RulesModel(api: api)
        await model.load()
        model.draft = "x"
        await model.add()
        XCTAssertEqual(api.rulesCalls, 2)
        XCTAssertEqual(model.groups.count, 1)
        XCTAssertEqual(model.draft, "")
        api.addRuleResult = .failure(APIError.invalid("empty"))
        await model.add()
        XCTAssertEqual(api.rulesCalls, 2)
    }

    func testToggleSucceedsAndFailureReverts() async {
        let api = FakeAPI()
        api.rulesResults = [.success([ruleGroup()])]
        let model = RulesModel(api: api)
        await model.load()
        await model.toggle(preferenceID: 1, index: 1)
        XCTAssertTrue(model.groups[0].rules[1].active)
        XCTAssertNil(model.message)
        api.setRuleResult = .failure(APIError.transport)
        await model.toggle(preferenceID: 1, index: 0)
        XCTAssertTrue(model.groups[0].rules[0].active, "reverted")
        XCTAssertEqual(model.message, "Can't reach earbrief. Check your connection.")
    }

    func testFailedToggleRevertsTheRightRuleAfterAReload() async {
        let api = FakeAPI()
        api.rulesResults = [.success([ruleGroup(id: 1)])]
        let model = RulesModel(api: api)
        await model.load()
        api.setRuleResult = .failure(APIError.transport)
        // A reload lands while the PATCH is pending: a new group goes in at index 0.
        api.setRuleHook = {
            api.rulesResults = [.success([ruleGroup(id: 2), ruleGroup(id: 1)])]
            api.rulesCalls = 0
            await model.load()
        }
        await model.toggle(preferenceID: 1, index: 0)
        XCTAssertEqual(model.groups.map(\.id), [2, 1])
        XCTAssertTrue(model.groups[1].rules[0].active, "reverted by id, not position")
        XCTAssertTrue(model.groups[0].rules[0].active, "other group untouched")
        XCTAssertEqual(model.message, "Can't reach earbrief. Check your connection.")
    }

    func testFeedLinkConfirmThenShowsURLAndLinks() async {
        let api = FakeAPI()
        api.newFeedLinkResult = .success("https://x.test/feed.xml?t=a")
        let model = FeedLinkModel(api: api)
        model.ask()
        XCTAssertTrue(model.confirming)
        XCTAssertEqual(api.newFeedLinkCalls, 0)
        await model.confirm()
        XCTAssertFalse(model.confirming)
        XCTAssertEqual(model.feedURL, "https://x.test/feed.xml?t=a")
        XCTAssertEqual(model.links.count, 3)
        model.dismissLink()
        XCTAssertNil(model.feedURL)
    }

    func testFeedLinkCancelMakesNoCall() {
        let api = FakeAPI()
        let model = FeedLinkModel(api: api)
        model.ask()
        model.cancel()
        XCTAssertEqual(api.newFeedLinkCalls, 0)
    }

    func testFeedOffGivesItsSentence() async {
        let api = FakeAPI()
        api.newFeedLinkResult = .failure(APIError.notFound)
        let model = FeedLinkModel(api: api)
        await model.confirm()
        XCTAssertNil(model.feedURL)
        XCTAssertEqual(model.message, "Other podcast apps aren't available right now. Listen in the Today tab.")
    }

    func testAppleCancelIsNotAFailure() {
        XCTAssertTrue(AppleSignIn.isCancel(ASAuthorizationError(.canceled)))
        XCTAssertFalse(AppleSignIn.isCancel(ASAuthorizationError(.failed)))
        XCTAssertFalse(AppleSignIn.isCancel(APIError.transport))
    }

    func testRoutes() {
        func me(_ started: Bool?) -> Me {
            Me(email: "a@x.test", status: "active", appleLinked: false,
               listener: started.map { ListenerInfo(name: "A", started: $0, timeZone: "UTC") })
        }
        XCTAssertEqual(AppRoute.for(.checking), .checking)
        XCTAssertEqual(AppRoute.for(.signedOut), .signedOut)
        XCTAssertEqual(AppRoute.for(.signedIn(me(nil))), .noListener)
        XCTAssertEqual(AppRoute.for(.signedIn(me(false))), .onboarding)
        XCTAssertEqual(AppRoute.for(.signedIn(me(true))), .home)
    }

    func testRefreshReadsMeAgain() async {
        let api = FakeAPI()
        api.meResult = .success(sampleMe)
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        await auth.refresh()
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
        XCTAssertEqual(api.meCalls, 1)
    }
}
