// EAR-B50: Today and Earlier. The rules and the words, the saved copy, launch and playback with no
// network, the block taps, the making screen and what the shell reloads on.
import SwiftUI
import XCTest
@testable import Earbrief

private func listed(
    _ id: Int, _ date: String, seconds: Int? = 360, stories: [EpisodeStory]? = nil
) -> Episode {
    Episode(id: id, date: date, title: "Title \(id)", durationSeconds: seconds, stories: stories)
}

private func dated(_ id: Int, _ date: String) -> EpisodeDetail {
    EpisodeDetail(
        id: id, date: date, title: "Title \(id)", durationSeconds: 30,
        audioURL: "https://media.example.test/audio/\(id).mp3?token=tok-secret&signature=sig-secret",
        chaptersURL: "https://media.example.test/chapters/\(id).json?signature=sig-secret",
        segments: sampleDetail().segments)
}

private func temporaryDirectory() -> URL {
    let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
    return url
}

private func putAudio(_ id: Int, in directory: URL) {
    let audio = directory.appendingPathComponent("E")
    try? FileManager.default.createDirectory(at: audio, withIntermediateDirectories: true)
    FileManager.default.createFile(atPath: audio.appendingPathComponent("\(id).mp3").path, contents: Data("x".utf8))
}

@MainActor
private func store(_ directory: URL) -> SavedEpisodes {
    SavedEpisodes(
        fileURL: directory.appendingPathComponent("saved.json"),
        downloads: DownloadStore(directory: directory.appendingPathComponent("E")))
}

// MARK: - decoding

final class TodayDecodingTests: XCTestCase {
    private func decode<T: Decodable>(_ type: T.Type, _ json: String) throws -> T {
        try JSONDecoder().decode(type, from: Data(json.utf8))
    }

    func testStoriesPresentNullAndMissing() throws {
        let base = #""id":1,"date":"2026-12-01","title":"t","duration_s":60"#
        let present = try decode(
            Episode.self,
            "{\(base),\"stories\":[{\"section\":{\"key\":\"world\",\"label\":\"World\"},\"duration_s\":61.5},{\"section\":null,\"duration_s\":2}]}")
        XCTAssertEqual(
            present.stories,
            [
                EpisodeStory(section: SectionTag(key: "world", label: "World"), durationSeconds: 61.5),
                EpisodeStory(section: nil, durationSeconds: 2),
            ])
        XCTAssertNil(try decode(Episode.self, "{\(base),\"stories\":null}").stories)
        XCTAssertNil(try decode(Episode.self, "{\(base)}").stories)
    }

    func testMissedPresentNullAndMissing() throws {
        XCTAssertEqual(try decode(EpisodeList.self, #"{"episodes":[],"missed":"2026-12-01"}"#).missed, "2026-12-01")
        XCTAssertNil(try decode(EpisodeList.self, #"{"episodes":[],"missed":null}"#).missed)
        XCTAssertNil(try decode(EpisodeList.self, #"{"episodes":[]}"#).missed)
    }

    func testTopicSectionAndDeliveryPresentNullAndMissing() throws {
        let topic = #""key":"k","name":"n","description":"d","region":null,"region_name":null,"chosen":true"#
        XCTAssertEqual(
            try decode(Topic.self, "{\(topic),\"section\":{\"key\":\"tech\",\"label\":\"Tech\"}}").section?.key, "tech")
        XCTAssertNil(try decode(Topic.self, "{\(topic),\"section\":null}").section)
        XCTAssertNil(try decode(Topic.self, "{\(topic)}").section)
        let listener = #""name":"n","started":true,"time_zone":"UTC""#
        XCTAssertEqual(try decode(ListenerInfo.self, "{\(listener),\"delivery\":\"As sent.\"}").delivery, "As sent.")
        XCTAssertNil(try decode(ListenerInfo.self, "{\(listener),\"delivery\":null}").delivery)
        XCTAssertNil(try decode(ListenerInfo.self, "{\(listener)}").delivery)
    }
}

// MARK: - which screen, and its words

final class TodayStateTests: XCTestCase {
    private let today = "2026-12-31"  // a Thursday

    private func state(
        hasList: Bool = true, _ episodes: [Episode] = [], missed: String? = nil, failure: APIError? = nil,
        network: Bool = true, onPhone: Set<Int> = []
    ) -> TodayState {
        TodayState.make(
            hasList: hasList, episodes: episodes, missed: missed, failure: failure, hasNetwork: network,
            today: today, onPhone: onPhone.contains)
    }

    private let todays = listed(2, "2026-12-31")
    private let older = listed(1, "2026-12-30")

    func testAFailedLoadShowsTodaysEpisodeWhenItIsOnThePhone() {
        XCTAssertEqual(
            state([todays, older], missed: "2026-12-31", failure: .transport, network: false, onPhone: [2]),
            .episode(todays, note: "You’re offline. This episode is saved on this phone."))
        XCTAssertEqual(
            state([todays], failure: .server(503), onPhone: [2]),
            .episode(todays, note: "This episode is saved on this phone."))
    }

    func testAFailedLoadWithoutTodaysEpisodeIsTheOfflineScreen() {
        // Today's is not on the phone; the older one is offered.
        XCTAssertEqual(
            state([todays, older], failure: .transport, network: false, onPhone: [1]),
            .offline(
                .init(
                    title: "You’re offline",
                    text: "Thursday’s episode isn’t on this phone yet. Connect to the internet to get it."),
                card: older))
        // The newest is on the phone but not dated today.
        XCTAssertEqual(
            state([older], failure: .transport, network: false, onPhone: [1]),
            .offline(.init(title: "You’re offline", text: "Connect to the internet to get your episode."), card: older))
        XCTAssertEqual(
            state([], failure: .transport, network: false),
            .offline(.init(title: "You’re offline", text: "Connect to the internet to get your episode."), card: nil))
        XCTAssertEqual(
            state([], failure: .transport),
            .offline(.init(title: "Can’t reach Earbrief", text: "Try again in a minute."), card: nil))
        XCTAssertEqual(
            state([], failure: .rateLimited),
            .offline(.init(title: "Something went wrong", text: "Try again in a minute."), card: nil))
        XCTAssertEqual(
            state(hasList: false, failure: .server(500)),
            .offline(.init(title: "Can’t reach Earbrief", text: "Try again in a minute."), card: nil))
    }

    func testThenMissedThenTheNewestThenMaking() {
        XCTAssertEqual(state([older], missed: today, onPhone: [1]), .missed(today, card: older))
        XCTAssertEqual(state([older], missed: today), .missed(today, card: nil))
        XCTAssertEqual(state([older]), .episode(older, note: nil), "whatever its date")
        XCTAssertEqual(state([]), .making)
        XCTAssertEqual(state(hasList: false), .loading)
    }

    @MainActor
    func testTheCardNeedsBothTheFileAndTheDetails() {
        let dir = temporaryDirectory()
        let saved = store(dir)
        saved.save(list: EpisodeList(episodes: [older]), ticket: 0)
        putAudio(1, in: dir)
        XCTAssertFalse(saved.isOnPhone(1), "file only")
        saved.save(detail: dated(1, "2026-12-30"), ticket: 0)
        XCTAssertTrue(saved.isOnPhone(1))
        try? FileManager.default.removeItem(at: dir.appendingPathComponent("E/1.mp3"))
        XCTAssertFalse(saved.isOnPhone(1), "details only")
    }

    func testAMissedDayFromAnEarlierDayIsIgnored() {
        XCTAssertEqual(state([older], missed: "2026-12-30", onPhone: [1]), .episode(older, note: nil))
        XCTAssertEqual(state([], missed: "2026-12-30"), .making)
        // The listener's zone can be ahead of the server's day.
        XCTAssertEqual(state([older], missed: "2027-01-01"), .missed("2027-01-01", card: nil))
    }

    func testTheMissedWords() {
        XCTAssertEqual(TodayState.missedTitle, "No episode today")
        XCTAssertEqual(
            TodayState.missedText("2026-12-31", today: today),
            "Thursday’s episode couldn’t be made. You don’t need to do anything.")
    }

    func testTheCountLine() {
        XCTAssertEqual(CountWords.line(stories: 1, seconds: 20), "One story in 1 minute")
        XCTAssertEqual(CountWords.line(stories: 6, seconds: 379), "Six stories in 6 minutes")
        XCTAssertEqual(CountWords.line(stories: 10, seconds: 600), "Ten stories in 10 minutes")
        XCTAssertEqual(CountWords.line(stories: 11, seconds: 90), "11 stories in 2 minutes")
        XCTAssertEqual(CountWords.line(stories: 6, seconds: nil), "Six stories")
        XCTAssertEqual(CountWords.line(stories: 0, seconds: 360), "6 minutes")
        XCTAssertNil(CountWords.line(stories: 0, seconds: nil))
    }

    func testHeadingsAndPlayLabels() {
        XCTAssertEqual(DayWords.heading(today, today: today), "Thursday’s episode")
        XCTAssertEqual(DayWords.heading("2026-12-25", today: today), "Friday’s episode")
        XCTAssertEqual(DayWords.heading("2026-12-24", today: today), "Episode for December 24")
        XCTAssertEqual(DayWords.heading("2025-12-03", today: today), "Episode for December 3, 2025")
        XCTAssertEqual(DayWords.playLabel(today, today: today), "Play Thursday’s episode")
        XCTAssertEqual(DayWords.playLabel("2026-12-03", today: today), "Play episode for December 3")
        XCTAssertEqual(DayWords.shortPlayLabel("2026-12-30", today: today), "Play Wednesday’s")
        XCTAssertEqual(DayWords.shortPlayLabel("2026-12-03", today: today), "Play")
    }

    func testTodayIsTheListenersDate() throws {
        // 23:30 UTC on the 30th is already the 31st in Tokyo and still the 30th in New York.
        let now = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-12-30T23:30:00Z"))
        XCTAssertEqual(DayWords.today(now, timeZone: "Asia/Tokyo"), "2026-12-31")
        XCTAssertEqual(DayWords.today(now, timeZone: "America/New_York"), "2026-12-30")
    }

    func testWeeksStartOnMondayAcrossTheYearEnd() {
        let episodes = [
            listed(1, "2027-01-04"), listed(2, "2027-01-03"), listed(3, "2026-12-28"),
            listed(4, "2026-12-27"), listed(5, "2025-12-31"),
        ]
        let weeks = DayWords.weeks(episodes, today: "2027-01-04")  // a Monday
        XCTAssertEqual(
            weeks.map(\.title),
            ["This week", "Last week", "Week of December 21, 2026", "Week of December 29, 2025"])
        XCTAssertEqual(weeks.map { $0.episodes.map(\.id) }, [[1], [2, 3], [4], [5]])
        XCTAssertEqual(weeks.map(\.isThisWeek), [true, false, false, false])
        XCTAssertEqual(DayWords.weeks([listed(1, "2026-12-07")], today: today).map(\.title), ["Week of December 7"])
    }

    func testWhatVoiceOverReads() {
        XCTAssertEqual(
            StoryBlock(segmentID: 1, title: "A title", section: SectionTag(key: "tech", label: "Tech"), seconds: 74)
                .spokenLabel,
            "A title, Tech, 1 minute 14 seconds")
        XCTAssertEqual(StoryBlock(segmentID: 1, title: "B", section: nil, seconds: 120).spokenLabel, "B, 2 minutes")
        XCTAssertEqual(CountWords.spokenLength(1), "1 second")
        XCTAssertEqual(
            CountWords.rowLabel(date: "2026-12-20", seconds: 360, onPhone: true, today: today),
            "Sunday, December 20, 6 minutes, on this phone")
        XCTAssertEqual(
            CountWords.rowLabel(date: "2025-12-20", seconds: nil, onPhone: false, today: today),
            "Saturday, December 20, 2025")
        XCTAssertEqual(CountWords.savedLine(seconds: 360), "6 minutes, saved on this phone")
    }

    func testStoriesAreTheSegmentsWithAnID() {
        XCTAssertEqual(StoryBlock.from(sampleDetail()).map(\.segmentID), [101, 102])
        XCTAssertTrue(StoryBlock.from(listed(1, today)).isEmpty)
    }

    func testBlockHeightsAreSharedByLengthAndNeverBelowTheMinimum() {
        XCTAssertEqual(StoryBlock.heights(weights: [1, 3], minimums: [44, 44], total: 400), [100, 300])
        XCTAssertEqual(StoryBlock.heights(weights: [1, 9], minimums: [60, 44], total: 200), [60, 140])
        // They do not fit: each keeps its minimum and the page scrolls.
        XCTAssertEqual(StoryBlock.heights(weights: [1, 1], minimums: [90, 90], total: 100), [90, 90])
    }

    /// The app never says when an episode will come; the server does.
    func testNoStringInTheAppSaysWhenAnEpisodeComes() throws {
        let app = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Earbrief")
        let files = try XCTUnwrap(FileManager.default.enumerator(at: app, includingPropertiesForKeys: nil))
        let literal = try NSRegularExpression(pattern: #""(?:[^"\\\n]|\\.)*""#)
        let word = try NSRegularExpression(pattern: #"\b(6\s?am|tomorrow|this morning|due)\b"#, options: .caseInsensitive)
        var read = 0
        for case let url as URL in files where url.pathExtension == "swift" && !url.path.contains("/Sample/") {
            read += 1
            let lines = try String(contentsOf: url, encoding: .utf8).split(separator: "\n")
                .filter { !$0.trimmingCharacters(in: .whitespaces).hasPrefix("//") }
            for line in lines.map(String.init) {
                for match in literal.matches(in: line, range: NSRange(line.startIndex..., in: line)) {
                    XCTAssertNil(
                        word.firstMatch(in: line, range: match.range), "\(url.lastPathComponent): \(line)")
                }
            }
        }
        XCTAssertGreaterThan(read, 20)
    }
}

// MARK: - the saved copy, and launching and playing with no network

@MainActor
final class SavedEpisodesTests: XCTestCase {
    private var dir: URL!
    override func setUp() async throws { dir = temporaryDirectory() }
    override func tearDown() async throws { try? FileManager.default.removeItem(at: dir) }

    private var file: URL { dir.appendingPathComponent("saved.json") }

    private func filled() -> SavedEpisodes {
        let saved = store(dir)
        saved.save(me: sampleMe, ticket: saved.ticket)
        saved.save(list: EpisodeList(episodes: [listed(5, "2026-12-05"), listed(4, "2026-12-04")]), ticket: saved.ticket)
        putAudio(4, in: dir)
        saved.save(detail: dated(4, "2026-12-04"), ticket: saved.ticket)
        saved.save(detail: dated(5, "2026-12-05"), ticket: saved.ticket)
        return saved
    }

    func testTheFileHoldsNoSignedLinkAndSurvivesARelaunch() throws {
        _ = filled()
        let text = String(decoding: try Data(contentsOf: file), as: UTF8.self)
        for secret in ["token", "signature", "sig-secret", "tok-secret", "media.example.test", "mp3"] {
            XCTAssertFalse(text.contains(secret), secret)
        }
        let again = store(dir)
        XCTAssertEqual(again.me, sampleMe)
        XCTAssertEqual(again.list?.episodes.map(\.id), [5, 4])
        XCTAssertEqual(again.detail(4)?.audioURL, "")
        XCTAssertEqual(again.detail(4)?.chaptersURL, "")
        XCTAssertEqual(try file.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup, true)
    }

    func testOnlyTheNewestAndTheDownloadedDetailsAreKept() {
        let saved = filled()
        saved.save(detail: dated(3, "2026-12-03"), ticket: saved.ticket)
        XCTAssertNil(saved.detail(3))
        XCTAssertNotNil(saved.detail(5))
        XCTAssertNotNil(saved.detail(4))
        try? FileManager.default.removeItem(at: dir.appendingPathComponent("E/4.mp3"))
        saved.prune()
        XCTAssertNil(saved.detail(4))
    }

    func testAnUnreadableFileIsNothingSaved() throws {
        try Data("not json".utf8).write(to: file)
        XCTAssertNil(store(dir).me)
        XCTAssertNil(store(dir).list)
    }

    func testAReplyAfterClearWritesNothing() {
        let saved = filled()
        let ticket = saved.ticket
        saved.clear()
        saved.save(me: sampleMe, ticket: ticket)
        saved.save(list: EpisodeList(episodes: [listed(5, "2026-12-05")]), ticket: ticket)
        saved.save(detail: dated(5, "2026-12-05"), ticket: ticket)
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
        XCTAssertNil(saved.me)
    }

    func testAListThatLandsAfterSignOutIsNotKept() async {
        let api = FakeAPI()
        let saved = filled()
        api.episodesResult = .success([listed(9, "2026-12-09")])
        api.episodesHook = { await MainActor.run { saved.clear() } }
        await EpisodesModel(api: api, saved: saved).load()
        XCTAssertNil(saved.list)
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
    }

    private func session(token: String? = "t", saved: SavedEpisodes) -> (AuthModel, FakeAPI, PlayerServices) {
        let api = FakeAPI()
        let services = PlayerServices(
            api: api, queue: ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json")),
            downloads: DownloadStore(directory: dir.appendingPathComponent("E")), reachability: nil, saved: saved)
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: token), saved: saved)
        auth.onSessionEnd = { services.clearLocalData() }
        return (auth, api, services)
    }

    func testEveryWayALoginEndsClearsTheCopy() async {
        let endings: [String: (AuthModel, FakeAPI) async -> Void] = [
            "sign out": { auth, api in
                api.meResult = .success(sampleMe)
                await auth.start()
                await auth.signOut()
            },
            "delete": { auth, api in
                api.meResult = .success(sampleMe)
                await auth.start()
                _ = await auth.deleteAccount()
            },
            "401": { auth, api in
                api.meResult = .success(sampleMe)
                await auth.start()
                await api.unauthenticated.fire()
            },
            "404 at launch": { auth, api in
                api.meResult = .failure(APIError.notFound)
                await auth.start()
            },
        ]
        for (name, end) in endings {
            let saved = filled()
            let (auth, api, _) = session(saved: saved)
            await end(auth, api)
            XCTAssertEqual(auth.state, .signedOut, name)
            XCTAssertNil(saved.me, name)
            XCTAssertNil(saved.list, name)
            XCTAssertFalse(FileManager.default.fileExists(atPath: file.path), name)
        }
    }

    func testLaunchWithNoNetworkSignsInFromTheCopyAndChecksAgain() async {
        for error in [APIError.transport, .server(503)] {
            let (auth, api, _) = session(saved: filled())
            api.meResult = .failure(error)
            await auth.start()
            XCTAssertEqual(auth.state, .signedIn(sampleMe), "\(error)")
            XCTAssertNil(auth.loadError)
            await auth.recheck()
            XCTAssertEqual(auth.state, .signedIn(sampleMe))
            XCTAssertTrue(auth.isUnverified)
            api.meResult = .success(sampleMe)
            await auth.recheck()
            XCTAssertFalse(auth.isUnverified)
        }
    }

    func testTheCheckAgainSignsOutOn404() async {
        let saved = filled()
        let (auth, api, _) = session(saved: saved)
        api.meResult = .failure(APIError.transport)
        await auth.start()
        api.meResult = .failure(APIError.notFound)
        await auth.recheck()
        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertNil(saved.me)
    }

    func testLaunchWithNothingSavedShowsRetryAndRefusalsSignOut() async {
        let (auth, api, _) = session(saved: store(dir))
        api.meResult = .failure(APIError.transport)
        await auth.start()
        XCTAssertEqual(auth.state, .checking)
        XCTAssertNotNil(auth.loadError)
        for error in [APIError.unauthorized("unauthenticated"), .notFound] {
            for saved in [filled(), store(temporaryDirectory())] {
                let (refused, fake, _) = session(saved: saved)
                fake.meResult = .failure(error)
                await refused.start()
                XCTAssertEqual(refused.state, .signedOut, "\(error)")
            }
        }
    }

    func testALaunchWithNoTokenClearsWhatAnyLoginLeaves() async {
        let saved = filled()
        let (auth, _, services) = session(token: nil, saved: saved)
        services.queue.enqueue([queued])
        await auth.start()
        XCTAssertEqual(auth.state, .signedOut)
        XCTAssertNil(saved.me)
        XCTAssertNil(services.downloads.localURL(for: 4))
        XCTAssertTrue(services.queue.pending.isEmpty)
        XCTAssertFalse(FileManager.default.fileExists(atPath: dir.appendingPathComponent("q.json").path))
    }

    func testALaunchThatCannotReadTheTokenClearsNothing() async {
        let saved = filled()
        let api = FakeAPI()
        let auth = AuthModel(api: api, tokens: LockedTokenStore(), saved: saved)
        auth.onSessionEnd = { XCTFail("nothing ended") }
        await auth.start()
        XCTAssertEqual(auth.state, .checking)
        XCTAssertNotNil(auth.loadError)
        XCTAssertEqual(saved.me, sampleMe)
        XCTAssertTrue(FileManager.default.fileExists(atPath: file.path))
        XCTAssertEqual(api.meCalls, 0)
    }

    /// The check again was refused for a login that has since been replaced.
    func testAnOldLoginsRefusalDoesNotEndTheNewOne() async {
        let (auth, api, _) = session(saved: filled())
        api.meResult = .failure(APIError.transport)
        await auth.start()
        api.meResult = .failure(APIError.notFound)
        api.meHook = {
            api.meHook = nil
            await auth.signOut()
            api.meResult = .success(sampleMe)
            await auth.signInWithApple(identityToken: "i", nonce: "n")
        }
        await auth.recheck()
        XCTAssertEqual(auth.state, .signedIn(sampleMe))
    }

    func testASendThatLandsAfterTheQueueIsClearedWritesNothingBack() async {
        let api = FakeAPI()
        let url = dir.appendingPathComponent("q.json")
        let queue = ListenQueue(api: api, fileURL: url)
        api.listenHook = { queue.clear() }
        queue.enqueue([queued])
        await queue.flush()
        XCTAssertFalse(FileManager.default.fileExists(atPath: url.path))
    }

    private var queued: ListenEvent {
        ListenEvent(id: UUID(), episodeID: 4, chapter: 0, kind: .start, positionMs: 0, occurredAt: Date())
    }

    private func player(_ api: FakeAPI, saved: SavedEpisodes) -> (PlayerModel, FakeAudioPlayer, RecordingSink) {
        let audio = FakeAudioPlayer()
        let sink = RecordingSink()
        let model = PlayerModel(
            episodeID: 4, api: api, player: audio, sink: sink,
            downloads: DownloadStore(directory: dir.appendingPathComponent("E")), nowPlaying: FakeNowPlaying(),
            remote: FakeRemote(), saved: saved,
            makeTracker: { detail in
                ListenTracker(
                    chapters: detail.segments.map { ($0.start, $0.end) }, episodeID: detail.id,
                    now: { Date() }, makeID: { UUID() })
            })
        return (model, audio, sink)
    }

    func testADownloadedEpisodePlaysWithNoNetwork() async {
        for error in [APIError.transport, .server(502)] {
            let api = FakeAPI()
            api.episodeResult = .failure(error)
            let (model, audio, sink) = player(api, saved: filled())
            await model.open()
            XCTAssertNil(model.message)
            XCTAssertEqual(model.detail?.title, "Title 4")
            XCTAssertEqual(audio.loaded.map(\.lastPathComponent), ["4.mp3"])
            XCTAssertTrue(audio.loaded[0].isFileURL)
            XCTAssertEqual(sink.events.map(\.kind), [.start])
            model.jump(toChapter: 2)
            XCTAssertEqual(sink.events.map(\.kind), [.start, .skip, .start], "the same events as online")
        }
    }

    func testNotFoundAndNotDownloadedSayWhatFailed() async {
        let api = FakeAPI()
        api.episodeResult = .failure(APIError.notFound)
        let (model, audio, _) = player(api, saved: filled())
        await model.open()
        XCTAssertNil(model.detail)
        XCTAssertNotNil(model.message)
        XCTAssertTrue(audio.loaded.isEmpty)

        let saved = filled()
        try? FileManager.default.removeItem(at: dir.appendingPathComponent("E/4.mp3"))
        api.episodeResult = .failure(APIError.transport)
        let (other, _, _) = player(api, saved: saved)
        await other.open()
        XCTAssertNil(other.detail)
        XCTAssertEqual(other.message, AuthModel.sentence(for: APIError.transport))
    }
}

// MARK: - the list, the block taps, the making screen and the reloads

@MainActor
final class TodayModelTests: XCTestCase {
    private var dir: URL!
    private var api: FakeAPI!
    private var queue: ListenQueue!
    private var ports: ShellPorts!
    private var services: PlayerServices!

    override func setUp() async throws {
        dir = temporaryDirectory()
        api = FakeAPI()
        api.episodeResults = [5: .success(sampleDetail()), 6: .success(dated(6, "2026-12-06"))]
        api.listenResults = [.failure(APIError.transport)]  // the queue keeps every event
        queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q.json"))
        ports = ShellPorts()
        services = ports.services(api: api, queue: queue, directory: dir)
    }

    override func tearDown() async throws { try? FileManager.default.removeItem(at: dir) }

    private var events: [String] {
        queue.pending.map { "\($0.kind.rawValue) \($0.episodeID) \($0.chapter)" }
    }

    func testAStoryOfANewEpisodeSendsOneStartForThatStory() async {
        await services.open(episodeID: 5, atStory: 102).value
        XCTAssertTrue(services.isNowPlayingShown)
        XCTAssertEqual(events, ["start 5 2"])
        XCTAssertEqual(services.current?.currentChapter, 2)
        XCTAssertTrue(ports.players[0].calls.contains("seek 20.0"))
    }

    func testAStoryOfThePlayingEpisodeJumpsThere() async {
        await services.open(episodeID: 5).value
        await services.open(episodeID: 5, atStory: 102).value
        XCTAssertEqual(ports.players.count, 1)
        XCTAssertEqual(events, ["start 5 0", "skip 5 0", "start 5 2"])
        XCTAssertEqual(services.current?.isPlaying, true)
    }

    func testAStoryOfThePausedEpisodeJumpsThereAndPlays() async {
        await services.open(episodeID: 5).value
        services.current?.togglePlay()  // the pause closes the chapter with a stop
        XCTAssertEqual(events, ["start 5 0", "stop 5 0"])
        await services.open(episodeID: 5, atStory: 101).value
        XCTAssertEqual(events, ["start 5 0", "stop 5 0", "start 5 1"])
        XCTAssertEqual(services.current?.isPlaying, true)
    }

    func testAStoryWhoseLoadFailedIsForgotten() async {
        api.episodeResults = [5: .failure(APIError.transport)]
        await services.open(episodeID: 5, atStory: 102).value
        api.episodeResults = [5: .success(sampleDetail())]
        await services.current?.open()
        XCTAssertEqual(events, ["start 5 0"])
    }

    func testAStoryWhoseReloadFailedLeavesPlayAtTheOldPlace() async {
        await services.open(episodeID: 5).value
        ports.players[0].onFailed?()
        api.episodeResults = [5: .failure(APIError.transport)]
        await services.open(episodeID: 5, atStory: 102).value
        api.episodeResults = [5: .success(sampleDetail())]
        await services.current?.open()
        XCTAssertEqual(services.current?.currentChapter, 0)
        XCTAssertEqual(events, ["start 5 0", "stop 5 0", "start 5 0"])
    }

    func testTheListStartsFromTheCopyAndKeepsItWhenTheLoadFails() async {
        let saved = store(dir)
        saved.save(list: EpisodeList(episodes: [listed(5, "2026-12-05")]), ticket: 0)
        api.episodesResult = .failure(APIError.transport)
        let model = EpisodesModel(api: api, saved: saved, hasNetwork: { false })
        XCTAssertEqual(model.episodes.map(\.id), [5])
        XCTAssertTrue(model.hasList)
        await model.load()
        XCTAssertEqual(model.episodes.map(\.id), [5])
        XCTAssertNotNil(model.message)
        XCTAssertFalse(model.failedWithNetwork)
    }

    func testEarlierLeavesOutOnlyTheEpisodeTodayShows() async {
        api.episodesResult = .success([listed(6, "2026-12-06"), listed(5, "2026-12-05")])
        let model = EpisodesModel(api: api)
        await model.load()
        XCTAssertEqual(model.earlier(today: "2026-12-06", onPhone: { _ in false }).map(\.id), [5])
        api.missed = "2026-12-07"
        await model.load()
        XCTAssertEqual(model.earlier(today: "2026-12-07", onPhone: { _ in false }).map(\.id), [6, 5])
    }

    func testTwoLoadsAtOnceMakeOneRequest() async {
        api.episodesHook = { try? await Task.sleep(for: .milliseconds(100)) }
        let model = EpisodesModel(api: api)
        async let first: Void = model.load()
        async let second: Void = model.load()
        _ = await (first, second)
        XCTAssertEqual(api.episodesCalls, 1)
    }

    final class Network: Reachability, @unchecked Sendable {
        var returned: (@Sendable () -> Void)?
        func start(_ onReachable: @escaping @Sendable () -> Void) {}
        func onReturn(_ onReturn: @escaping @Sendable () -> Void) { returned = onReturn }
    }

    @Observable final class Phase {
        var value = ScenePhase.inactive
    }

    private struct Host<Content: View>: View {
        let phase: Phase
        let content: Content
        var body: some View { content.environment(\.scenePhase, phase.value) }
    }

    func testComingToTheFrontAndTheNetworkReturningEachReloadOnce() async throws {
        let network = Network()
        let services = PlayerServices(
            api: api, queue: queue, downloads: DownloadStore(directory: dir.appendingPathComponent("E")),
            reachability: network)
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "t"))
        let phase = Phase()
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
        let window = UIWindow(windowScene: scene)
        window.rootViewController = UIHostingController(
            rootView: Host(
                phase: phase,
                content: HomeView(auth: auth, api: api, services: services, me: sampleMe, tabs: AppTabs())))
        window.makeKeyAndVisible()
        defer { window.isHidden = true }
        func settle() async throws { try await Task.sleep(for: .milliseconds(800)) }

        try await settle()
        var loads = api.episodesCalls
        phase.value = .active
        try await settle()
        XCTAssertEqual(api.episodesCalls, loads + 1, "to the front")
        loads = api.episodesCalls
        network.returned?()
        try await settle()
        XCTAssertEqual(api.episodesCalls, loads + 1, "network back")
    }

    func testTheMakingScreenShowsTheServersWordsAndReloadsWhenPublished() async {
        api.topicsResult = .success([
            Topic(key: "b", name: "B", description: "", region: nil, regionName: nil, chosen: true,
                  section: SectionTag(key: "tech", label: "Tech")),
            topic("x"), topic("a", chosen: true),
        ])
        api.firstEpisodeResults = [
            .success(FirstEpisodeState(state: "running", message: "As sent.")),
            .success(FirstEpisodeState(state: "published", message: "Done.")),
        ]
        let episodes = EpisodesModel(api: api)
        var seen: [String?] = []
        var model: MakingModel!
        model = MakingModel(api: api, episodes: episodes) { _ in
            seen = [model.title, model.message, model.mixTitle]
        }
        XCTAssertEqual(model.title, "Your first episode")
        await model.run()
        XCTAssertEqual(seen, ["Making your first episode", "As sent.", "Change your mix while you wait"])
        XCTAssertEqual(model.chosen.map(\.key), ["b", "a"])
        XCTAssertEqual(model.title, "Your first episode")
        XCTAssertEqual(model.mixTitle, "Change your mix")
        XCTAssertEqual(api.episodesCalls, 1)
    }

    func testLeavingTheMakingScreenStopsTheChecks() async {
        api.firstEpisodeResults = [.success(FirstEpisodeState(state: "queued", message: "Waiting."))]
        let model = MakingModel(api: api, episodes: EpisodesModel(api: api))
        let run = Task { await model.run() }
        try? await Task.sleep(for: .milliseconds(200))
        run.cancel()
        await run.value
        XCTAssertEqual(api.firstEpisodeCalls, 1)
        XCTAssertEqual(api.episodesCalls, 0)
    }
}

#if DEBUG
final class TodaySampleTests: XCTestCase {
    func testTheScenariosHoldWhatTheirScreensShow() {
        XCTAssertEqual(SampleData(scenario: .ready).episodes.first?.date, SampleData.today)
        XCTAssertFalse(SampleData(scenario: .ready).onPhone.isEmpty)
        XCTAssertTrue(SampleData(scenario: .offline).isOffline)
        XCTAssertFalse(SampleData(scenario: .offline).onPhone.contains(SampleData(scenario: .offline).episodes[0].id))
        XCTAssertTrue(SampleData(scenario: .offlineEmpty).onPhone.isEmpty)
        XCTAssertNotNil(SampleData(scenario: .missed).missed)
        XCTAssertNotNil(SampleData(scenario: .missed).delivery)
        XCTAssertTrue(SampleData(scenario: .missedEmpty).onPhone.isEmpty)
        XCTAssertTrue(SampleData(scenario: .making).episodes.isEmpty)
        XCTAssertTrue(SampleData(scenario: .noSections).episodes.allSatisfy { $0.stories == nil })
        XCTAssertEqual(DayWords.today(SampleData.now, timeZone: "America/New_York"), SampleData.today)
    }
}
#endif

private struct LockedTokenStore: TokenStore {
    func load() -> String? { nil }
    func lookup() -> TokenLookup { .locked }
    func save(_ token: String) {}
    func clear() {}
}

// MARK: - files and a token that cannot be read

/// No permission to read stands in for the protection the files have before the first unlock.
private func permit(_ mode: Int, _ file: URL) throws {
    try FileManager.default.setAttributes([.posixPermissions: mode], ofItemAtPath: file.path)
}

private func event(_ chapter: Int) -> ListenEvent {
    ListenEvent(id: UUID(), episodeID: 4, chapter: chapter, kind: .start, positionMs: 0, occurredAt: Date())
}

private final class SwitchTokenStore: TokenStore, @unchecked Sendable {
    var locked = true
    var cleared = false
    func load() -> String? { locked || cleared ? nil : "t" }
    func lookup() -> TokenLookup { locked ? .locked : load().map(TokenLookup.token) ?? .missing }
    func save(_ token: String) { cleared = false }
    func clear() { cleared = true }
}

@MainActor
final class UnreadableTests: XCTestCase {
    private var dir: URL!
    private var savedFile: URL { dir.appendingPathComponent("saved.json") }
    private var queueFile: URL { dir.appendingPathComponent("q.json") }

    override func setUp() async throws { dir = temporaryDirectory() }
    override func tearDown() async throws { try? FileManager.default.removeItem(at: dir) }

    func testAnUnreadableCopyIsNotWrittenOverAndIsAddedTo() throws {
        putAudio(4, in: dir)
        let old = store(dir)
        old.save(me: sampleMe, ticket: old.ticket)
        old.save(detail: dated(4, "2026-12-04"), ticket: old.ticket)
        try permit(0, savedFile)
        let saved = store(dir)
        XCTAssertNil(saved.me)
        saved.save(list: EpisodeList(episodes: [listed(5, "2026-12-05")]), ticket: saved.ticket)
        saved.save(detail: dated(5, "2026-12-05"), ticket: saved.ticket)
        try permit(0o600, savedFile)
        XCTAssertNil(store(dir).list, "nothing was written over it")
        saved.reload()
        saved.prune()
        for copy in [saved, store(dir)] {
            XCTAssertEqual(copy.me, sampleMe)
            XCTAssertEqual(copy.list?.episodes.map(\.id), [5])
            XCTAssertNotNil(copy.detail(4))
            XCTAssertNotNil(copy.detail(5))
        }
    }

    func testTheEndOfALoginDeletesFilesItCannotRead() throws {
        let api = FakeAPI()
        ListenQueue(api: api, fileURL: queueFile).enqueue([event(1)])
        let old = store(dir)
        old.save(me: sampleMe, ticket: old.ticket)
        try permit(0, queueFile)
        try permit(0, savedFile)
        ListenQueue(api: api, fileURL: queueFile).clear()
        store(dir).clear()
        XCTAssertFalse(FileManager.default.fileExists(atPath: queueFile.path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: savedFile.path))
    }

    func testAFileThatDoesNotDecodeCountsAsEmpty() throws {
        try Data("junk".utf8).write(to: queueFile)
        try Data("junk".utf8).write(to: savedFile)
        let queue = ListenQueue(api: FakeAPI(), fileURL: queueFile)
        queue.enqueue([event(1)])
        XCTAssertEqual(ListenQueue(api: FakeAPI(), fileURL: queueFile).pending.count, 1)
        let saved = store(dir)
        saved.save(me: sampleMe, ticket: saved.ticket)
        XCTAssertEqual(store(dir).me, sampleMe)
    }

    func testOnlyNoSuchItemOrNotATokenIsMissing() {
        let token = Data("t".utf8)
        XCTAssertEqual(KeychainTokenStore.answer(status: errSecSuccess, data: token), .token("t"))
        XCTAssertEqual(KeychainTokenStore.answer(status: errSecItemNotFound, data: nil), .missing)
        XCTAssertEqual(KeychainTokenStore.answer(status: errSecSuccess, data: Data([0xff, 0xfe])), .missing)
        XCTAssertEqual(KeychainTokenStore.answer(status: errSecSuccess, data: Data()), .missing)
        for status in [errSecInteractionNotAllowed, errSecMissingEntitlement, errSecNotAvailable, errSecAuthFailed, errSecIO] {
            XCTAssertEqual(KeychainTokenStore.answer(status: status, data: nil), .locked, "\(status)")
        }
    }

    func testAnUnreadableTokenSendsNothingAndKeepsTheQueue() async {
        let client = APIClient(baseURL: URL(string: "https://api.example.test")!, tokens: SwitchTokenStore())
        let queue = ListenQueue(api: client, fileURL: queueFile)
        queue.enqueue([event(1)])
        await queue.flush()
        XCTAssertEqual(queue.pending.count, 1)
        do {
            _ = try await client.me()
            XCTFail("expected tokenUnreadable")
        } catch {
            XCTAssertEqual(error as? APIError, .tokenUnreadable)
        }
    }

    private func locked(center: NotificationCenter = NotificationCenter())
        -> (AuthModel, SwitchTokenStore, PlayerServices)
    {
        putAudio(4, in: dir)
        let api = FakeAPI()
        api.meResult = .success(sampleMe)
        let downloads = DownloadStore(directory: dir.appendingPathComponent("E"))
        let saved = store(dir)
        saved.save(me: sampleMe, ticket: saved.ticket)
        let services = PlayerServices(
            api: api, queue: ListenQueue(api: api, fileURL: queueFile), downloads: downloads,
            reachability: nil, saved: saved)
        services.queue.enqueue([event(1)])
        let tokens = SwitchTokenStore()
        let auth = AuthModel(api: api, tokens: tokens, saved: saved, center: center)
        auth.onSessionEnd = { services.clearLocalData() }
        return (auth, tokens, services)
    }

    func testBecomingActiveOrUnlockedChecksAgainWithoutATap() async {
        for name in [
            UIApplication.didBecomeActiveNotification,
            UIApplication.protectedDataDidBecomeAvailableNotification,
        ] {
            let center = NotificationCenter()
            let (auth, tokens, _) = locked(center: center)
            var checks = 0
            auth.onStart = { checks += 1 }
            center.post(name: name, object: nil)
            XCTAssertNil(auth.recovery, "nothing has stopped yet")
            await auth.start()
            tokens.locked = false
            center.post(name: name, object: nil)
            await auth.recovery?.value
            XCTAssertEqual(auth.state, .signedIn(sampleMe), name.rawValue)
            center.post(name: name, object: nil)
            await auth.recovery?.value
            XCTAssertEqual(checks, 2, "no check once signed in")
        }
    }

    func testAnOldLoginsLateAnswerLeavesTheNextQueue() async {
        for late in [APIError.notFound, .notSignedIn, .invalid(nil), .transport] {
            let api = FakeAPI()
            api.listenResults = [.failure(late), .failure(APIError.server(503))]
            let queue = ListenQueue(api: api, fileURL: queueFile)
            let next = event(2)
            api.listenHook = {
                api.listenHook = nil
                queue.clear()
                queue.enqueue([next])
            }
            queue.enqueue([event(1)])
            await queue.flush()
            XCTAssertEqual(queue.pending.map(\.id), [next.id], "\(late)")
            XCTAssertEqual(ListenQueue(api: api, fileURL: queueFile).pending.map(\.id), [next.id], "\(late)")
            XCTAssertEqual(api.listenSent.last?.map(\.id), [next.id], "it goes on to send the new one")
            queue.clear()
        }
    }
}
