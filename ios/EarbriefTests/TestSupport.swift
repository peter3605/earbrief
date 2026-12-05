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
    func me() async throws -> Me { meCalls += 1; return try meResult.get() }
    func linkApple(identityToken: String, nonce: String) async throws { try linkAppleResult.get() }
    func deleteAccount() async throws { try deleteResult.get() }

    func topics() async throws -> [Topic] { fatalError("unused") }
    func setTopics(_ keys: [String]) async throws -> [String] { fatalError("unused") }
    func rules() async throws -> [RuleGroup] { fatalError("unused") }
    func addRule(text: String) async throws -> RuleAdded { fatalError("unused") }
    func setRule(preferenceID: Int, index: Int, active: Bool) async throws { fatalError("unused") }
    func episodes() async throws -> [Episode] { fatalError("unused") }
    func episode(id: Int) async throws -> EpisodeDetail { fatalError("unused") }
    func rate(episodeID: Int, segmentID: Int, rating: Int) async throws -> RatingReply {
        fatalError("unused")
    }
    func newFeedLink() async throws -> String { fatalError("unused") }
    func onboardingAbout(want: String, dontWant: String, opml: String?, timeZone: String?) async throws -> String? {
        fatalError("unused")
    }
    func firstEpisode() async throws -> FirstEpisodeState { fatalError("unused") }
}

let sampleMe = Me(
    email: "a@example.com", status: "active", appleLinked: false,
    listener: ListenerInfo(name: "A", started: true, timeZone: "America/New_York"))
