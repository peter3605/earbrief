import XCTest
@testable import Earbrief

@MainActor
final class DownloadStoreTests: XCTestCase {
    var dir: URL!
    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    func store() -> DownloadStore {
        DownloadStore(directory: dir.appendingPathComponent("Episodes"), session: StubProtocol.session())
    }

    func testSuccessWritesTheFileExcludedFromBackup() async throws {
        StubProtocol.install { _ in .init(status: 200, body: "audio-bytes") }
        let s = store()
        await s.download(episodeID: 5, from: "https://example.test/a.mp3?sig=x")
        XCTAssertEqual(s.state(for: 5), .downloaded)
        let file = try XCTUnwrap(s.localURL(for: 5))
        XCTAssertEqual(file.lastPathComponent, "5.mp3")
        XCTAssertEqual(file.deletingLastPathComponent().lastPathComponent, "Episodes")
        XCTAssertEqual(try Data(contentsOf: file), Data("audio-bytes".utf8))
        let values = try file.resourceValues(forKeys: [.isExcludedFromBackupKey])
        XCTAssertEqual(values.isExcludedFromBackup, true)
    }

    func testFailureShowsASentenceAndWritesNothing() async {
        StubProtocol.install { _ in .init(status: 403) }
        let s = store()
        await s.download(episodeID: 5, from: "https://example.test/a.mp3")
        XCTAssertEqual(s.state(for: 5), .failed("Couldn't download this episode. Try again."))
        XCTAssertNil(s.localURL(for: 5))

        StubProtocol.install { _ in .init(status: 0, error: URLError(.notConnectedToInternet)) }
        await s.download(episodeID: 6, from: "https://example.test/a.mp3")
        XCTAssertEqual(s.state(for: 6), .failed("Can't reach earbrief. Check your connection."))
        XCTAssertNil(s.localURL(for: 6))
    }

    func testRemoveDeletesTheFile() async throws {
        StubProtocol.install { _ in .init(status: 200, body: "x") }
        let s = store()
        await s.download(episodeID: 5, from: "https://example.test/a.mp3")
        let file = try XCTUnwrap(s.localURL(for: 5))
        s.remove(episodeID: 5)
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
        XCTAssertEqual(s.state(for: 5), DownloadState.none)
    }

    func testSignOutAndDeletionRemoveEveryFileAndClearTheQueue() async throws {
        for deleting in [false, true] {
            StubProtocol.install { _ in .init(status: 200, body: "x") }
            let s = store()
            await s.download(episodeID: 5, from: "https://example.test/a.mp3")
            await s.download(episodeID: 6, from: "https://example.test/b.mp3")
            let api = FakeAPI()
            api.listenResults = [.failure(APIError.transport)]
            let queue = ListenQueue(api: api, fileURL: dir.appendingPathComponent("q-\(deleting).json"))
            queue.enqueue([ListenQueueTests.event(1)])
            XCTAssertEqual(queue.pending.count, 1)

            let services = PlayerServices(api: api, queue: queue, downloads: s)
            api.meResult = .success(sampleMe)
            let store = MemoryTokenStore(token: "t")
            let auth = AuthModel(api: api, tokens: store)
            auth.onSessionEnd = { services.clearLocalData() }
            await auth.start()
            if deleting { await auth.deleteAccount() } else { await auth.signOut() }

            XCTAssertEqual(auth.state, .signedOut)
            XCTAssertNil(s.localURL(for: 5))
            XCTAssertNil(s.localURL(for: 6))
            XCTAssertEqual(queue.pending, [])
            XCTAssertEqual(s.state(for: 5), DownloadState.none)
        }
    }
}

final class ListenEventsClientTests: XCTestCase {
    func client(token: String? = "tok") -> APIClient {
        APIClient(
            baseURL: URL(string: "https://api.example.test")!, tokens: MemoryTokenStore(token: token),
            session: StubProtocol.session())
    }

    func testSendsTheBatchAndDecodesTheReply() async throws {
        StubProtocol.install { _ in .init(status: 200, body: #"{"accepted":1,"duplicates":2,"rejected":3}"#) }
        let event = ListenEvent(
            id: UUID(uuidString: "ABCDEF00-0000-0000-0000-000000000001")!, episodeID: 5, chapter: 2,
            kind: .skip, positionMs: 1234, occurredAt: Date(timeIntervalSince1970: 1_800_000_000.5))
        let reply = try await client().sendListenEvents([event])
        XCTAssertEqual(reply, ListenEventsReply(accepted: 1, duplicates: 2, rejected: 3))

        let sent = try XCTUnwrap(StubProtocol.sent.last)
        XCTAssertEqual(sent.request.httpMethod, "POST")
        XCTAssertEqual(sent.request.url?.path, "/api/v1/listen-events")
        XCTAssertEqual(sent.request.value(forHTTPHeaderField: "Authorization"), "Bearer tok")
        let body = try XCTUnwrap(JSONSerialization.jsonObject(with: XCTUnwrap(sent.body)) as? [String: Any])
        let events = try XCTUnwrap(body["events"] as? [[String: Any]])
        XCTAssertEqual(events.count, 1)
        let sentEvent = events[0]
        XCTAssertEqual(Set(sentEvent.keys), ["id", "episode_id", "chapter", "kind", "position_ms", "occurred_at"])
        XCTAssertEqual(sentEvent["id"] as? String, "abcdef00-0000-0000-0000-000000000001")
        XCTAssertEqual(sentEvent["episode_id"] as? Int, 5)
        XCTAssertEqual(sentEvent["chapter"] as? Int, 2)
        XCTAssertEqual(sentEvent["kind"] as? String, "skip")
        XCTAssertEqual(sentEvent["position_ms"] as? Int, 1234)
        XCTAssertEqual(sentEvent["occurred_at"] as? String, "2027-01-15T08:00:00.500Z")
    }

    func testNoTokenIsNotSignedInWithoutTheNetwork() async {
        StubProtocol.install { _ in .init(status: 200) }
        let before = StubProtocol.sent.count
        do {
            _ = try await client(token: nil).sendListenEvents([])
            XCTFail("expected a failure")
        } catch {
            XCTAssertEqual(error as? APIError, .notSignedIn)
        }
        XCTAssertEqual(StubProtocol.sent.count, before)
    }

    func testStatusesMapToErrors() async {
        for (status, expected) in [(404, APIError.notFound), (422, .invalid(nil)), (429, .rateLimited), (503, .server(503))] {
            StubProtocol.install { _ in .init(status: status) }
            do {
                _ = try await client().sendListenEvents([])
                XCTFail("expected a failure")
            } catch {
                XCTAssertEqual(error as? APIError, expected)
            }
        }
    }

    func testAnEventSurvivesTheQueueFile() throws {
        let event = ListenQueueTests.event(9)
        let data = try JSONEncoder().encode([event])
        XCTAssertEqual(try JSONDecoder().decode([ListenEvent].self, from: data), [event])
    }
}

final class BackgroundAudioTests: XCTestCase {
    /// The tests run inside the app, so its Info.plist is the built one.
    func testAudioBackgroundModeIsSet() {
        let modes = Bundle.main.object(forInfoDictionaryKey: "UIBackgroundModes") as? [String]
        XCTAssertEqual(modes, ["audio"])
    }
}
