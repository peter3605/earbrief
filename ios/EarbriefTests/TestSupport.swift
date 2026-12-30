import Foundation
import XCTest
@testable import Earbrief

/// Answers requests from a closure and records what was sent. The handler gets the request and
/// its body bytes.
final class StubProtocol: URLProtocol, @unchecked Sendable {
    struct Reply { var status: Int; var body: String = "{}" ; var error: Error? = nil }
    struct Sent { let request: URLRequest; let body: Data? }

    nonisolated(unsafe) private static var handler: (@Sendable (URLRequest) -> Reply)?
    nonisolated(unsafe) private static var log: [Sent] = []
    private static let lock = NSLock()

    static func install(_ handler: @escaping @Sendable (URLRequest) -> Reply) {
        lock.withLock { self.handler = handler; log = [] }
    }
    static var sent: [Sent] { lock.withLock { log } }

    static func session() -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [StubProtocol.self]
        return URLSession(configuration: config)
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        var body = request.httpBody
        if body == nil, let stream = request.httpBodyStream {
            stream.open()
            var data = Data()
            var buffer = [UInt8](repeating: 0, count: 4096)
            while stream.hasBytesAvailable {
                let n = stream.read(&buffer, maxLength: buffer.count)
                if n <= 0 { break }
                data.append(buffer, count: n)
            }
            stream.close()
            body = data
        }
        let handler = Self.lock.withLock { () -> (@Sendable (URLRequest) -> Reply)? in
            Self.log.append(Sent(request: request, body: body))
            return Self.handler
        }
        let reply = handler?(request) ?? Reply(status: 500)
        if let error = reply.error {
            client?.urlProtocol(self, didFailWithError: error)
            return
        }
        let response = HTTPURLResponse(
            url: request.url!, statusCode: reply.status, httpVersion: "HTTP/1.1",
            headerFields: ["Content-Type": "application/json"])!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(reply.body.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

/// A fake EarbriefAPI for view-model tests. Only `me`, `signIn`, `signOut` and friends used by
/// AuthModel are configurable; the rest fail the test if called.
final class FakeAPI: EarbriefAPI, @unchecked Sendable {
    let unauthenticated = UnauthenticatedHook()
    var meResult: Result<Me, Error> = .failure(APIError.notFound)
    var signInResult: Result<Void, Error> = .success(())
    var requestLinkResult: Result<Void, Error> = .success(())
    var deleteResult: Result<Void, Error> = .success(())
    var linkAppleResult: Result<Void, Error> = .success(())
    var signOutResult: Result<Void, Error> = .success(())
    var signOutCalls = 0
    var meCalls = 0

    func requestSigninLink(email: String) async throws { try requestLinkResult.get() }
    func signIn(linkToken: String) async throws -> Date { try signInResult.get(); return Date() }
    func signInWithApple(identityToken: String, nonce: String) async throws -> Date {
        try signInResult.get(); return Date()
    }
    func signOut() async throws { signOutCalls += 1; try signOutResult.get() }
    /// Runs before `me` returns, so a test can hold it.
    var meHook: (() async -> Void)?
    func me() async throws -> Me {
        meCalls += 1
        let result = meResult
        await meHook?()
        return try result.get()
    }
    func linkApple(identityToken: String, nonce: String) async throws { try linkAppleResult.get() }
    func deleteAccount() async throws { try deleteResult.get() }

    var topicsResult: Result<[Topic], Error> = .success([])
    var setTopicsResult: Result<[String], Error> = .success([])
    var setTopicsSent: [[String]] = []
    var rulesResults: [Result<[RuleGroup], Error>] = [.success([])]
    var rulesCalls = 0
    var addRuleResult: Result<RuleAdded, Error> = .failure(APIError.transport)
    var addRuleSent: [String] = []
    var addRuleHook: (() async -> Void)?
    var setRuleResult: Result<Void, Error> = .success(())
    var setRuleHook: (() async -> Void)?
    var episodesResult: Result<[Episode], Error> = .success([])
    var newFeedLinkResult: Result<String, Error> = .failure(APIError.notFound)
    var newFeedLinkCalls = 0
    var aboutResult: Result<String?, Error> = .success(nil)
    struct AboutSent: Equatable { let want: String; let dontWant: String; let opml: String?; let timeZone: String? }
    var aboutSent: [AboutSent] = []
    var firstEpisodeResults: [Result<FirstEpisodeState, Error>] = []
    var firstEpisodeCalls = 0

    func topics() async throws -> [Topic] {
        let result = topicsResult
        await topicsHook?()
        return try result.get()
    }
    /// Runs before a save returns, so a test can release each reply by hand.
    var setTopicsHook: (() async -> Void)?
    var topicsHook: (() async -> Void)?
    func setTopics(_ keys: [String]) async throws -> [String] {
        setTopicsSent.append(keys)
        await setTopicsHook?()
        return try setTopicsResult.get()
    }
    var timeZoneResult: Result<Void, Error> = .success(())
    var timeZoneSent: [String] = []
    var timeZoneDelivery: String?
    var timeZoneHook: (() async -> Void)?
    func setTimeZone(_ identifier: String) async throws -> TimeZoneReply {
        timeZoneSent.append(identifier)
        await timeZoneHook?()
        try timeZoneResult.get()
        return TimeZoneReply(timeZone: identifier, delivery: timeZoneDelivery)
    }
    var importResult: Result<Int, Error> = .success(1)
    var importSent: [String] = []
    var importHook: (() async -> Void)?
    func importShows(opml: String) async throws -> Int {
        importSent.append(opml)
        await importHook?()
        return try importResult.get()
    }
    var rulesHook: (() async -> Void)?
    func rules() async throws -> [RuleGroup] {
        let i = min(rulesCalls, rulesResults.count - 1)
        rulesCalls += 1
        await rulesHook?()
        return try rulesResults[i].get()
    }
    func addRule(text: String) async throws -> RuleAdded {
        addRuleSent.append(text)
        await addRuleHook?()
        return try addRuleResult.get()
    }
    func setRule(preferenceID: Int, index: Int, active: Bool) async throws {
        await setRuleHook?()
        try setRuleResult.get()
    }
    var episodesCalls = 0
    var missed: String?
    /// Runs before the list returns, so a test can hold it.
    var episodesHook: (() async -> Void)?
    func episodes() async throws -> [Episode] {
        episodesCalls += 1
        await episodesHook?()
        return try episodesResult.get()
    }
    func episodeList() async throws -> EpisodeList {
        EpisodeList(episodes: try await episodes(), missed: missed)
    }
    var episodeResult: Result<EpisodeDetail, Error> = .failure(APIError.notFound)
    var episodeCalls: [Int] = []
    /// Per-episode replies, ahead of `episodeResult`.
    var episodeResults: [Int: Result<EpisodeDetail, Error>] = [:]
    /// Runs before a load returns, so a test can hold it.
    var episodeHook: ((Int) async -> Void)?
    func episode(id: Int) async throws -> EpisodeDetail {
        episodeCalls.append(id)
        let result = episodeResults[id] ?? episodeResult
        await episodeHook?(id)
        return try result.get()
    }
    var rateResult: Result<Void, Error> = .success(())
    var rateSent: [(episodeID: Int, segmentID: Int, rating: Int)] = []
    func rate(episodeID: Int, segmentID: Int, rating: Int) async throws -> RatingReply {
        rateSent.append((episodeID, segmentID, rating))
        try rateResult.get()
        return RatingReply(segmentID: segmentID, rating: rating)
    }
    /// Results for successive `sendListenEvents` calls; the last repeats.
    var listenResults: [Result<ListenEventsReply, Error>] = [.success(ListenEventsReply(accepted: 0, duplicates: 0, rejected: 0))]
    var listenSent: [[ListenEvent]] = []
    var listenHook: (() async -> Void)?
    func sendListenEvents(_ events: [ListenEvent]) async throws -> ListenEventsReply {
        let i = min(listenSent.count, listenResults.count - 1)
        listenSent.append(events)
        await listenHook?()
        return try listenResults[i].get()
    }
    func newFeedLink() async throws -> String {
        newFeedLinkCalls += 1
        return try newFeedLinkResult.get()
    }
    /// Runs before the onboarding reply returns, so a test can hold it.
    var aboutHook: (() async -> Void)?
    func onboardingAbout(want: String, dontWant: String, opml: String?, timeZone: String?) async throws -> String? {
        aboutSent.append(AboutSent(want: want, dontWant: dontWant, opml: opml, timeZone: timeZone))
        let result = aboutResult
        await aboutHook?()
        return try result.get()
    }
    func firstEpisode() async throws -> FirstEpisodeState {
        // An empty list shows the making screen, which asks even in tests that are not about it.
        guard !firstEpisodeResults.isEmpty else { throw APIError.notFound }
        let i = min(firstEpisodeCalls, firstEpisodeResults.count - 1)
        firstEpisodeCalls += 1
        return try firstEpisodeResults[i].get()
    }
}

func topic(_ key: String, chosen: Bool = false) -> Topic {
    Topic(key: key, name: key.capitalized, description: "About \(key)", region: nil, regionName: nil, chosen: chosen)
}

func ruleGroup(id: Int = 1, rules: [(Int, Bool)] = [(0, true), (1, false)]) -> RuleGroup {
    RuleGroup(
        id: id, text: "skip sport", createdAt: "2026-12-01", fromSignup: false,
        rules: rules.map { RuleItem(index: $0.0, text: "rule \($0.0)", active: $0.1) })
}

let sampleMe = Me(
    email: "a@example.com", status: "active", appleLinked: false,
    listener: ListenerInfo(name: "A", started: true, timeZone: "America/New_York"))

/// A `PlayerServices` on fakes, keeping every port it made, one of each per player.
@MainActor
final class ShellPorts {
    private(set) var players: [FakeAudioPlayer] = []
    private(set) var nowPlaying: [FakeNowPlaying] = []
    private(set) var remotes: [FakeRemote] = []

    func services(api: FakeAPI, queue: ListenQueue, directory: URL) -> PlayerServices {
        PlayerServices(
            api: api, queue: queue,
            downloads: DownloadStore(directory: directory.appendingPathComponent("E")), reachability: nil,
            makeAudioPlayer: { let made = FakeAudioPlayer(); self.players.append(made); return made },
            makeNowPlaying: { let made = FakeNowPlaying(); self.nowPlaying.append(made); return made },
            makeRemote: { let made = FakeRemote(); self.remotes.append(made); return made })
    }
}
