import XCTest
@testable import Earbrief

final class ListenQueueTests: XCTestCase {
    var dir: URL!
    var file: URL { dir.appendingPathComponent("listen-queue.json") }

    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    }
    override func tearDown() { try? FileManager.default.removeItem(at: dir) }

    static func event(_ n: Int, kind: ListenKind = .start) -> ListenEvent {
        ListenEvent(
            id: UUID(uuidString: String(format: "00000000-0000-0000-0000-%012d", n))!, episodeID: 1,
            chapter: 0, kind: kind, positionMs: n, occurredAt: Date(timeIntervalSince1970: 1_800_000_000 + Double(n)))
    }
    static func events(_ range: ClosedRange<Int>) -> [ListenEvent] { range.map { event($0) } }

    func queue(_ api: FakeAPI, reachability: (any Reachability)? = nil) -> ListenQueue {
        ListenQueue(api: api, fileURL: file, reachability: reachability)
    }

    final class FakeReachability: Reachability, @unchecked Sendable {
        var handler: (@Sendable () -> Void)?
        func start(_ onReachable: @escaping @Sendable () -> Void) { handler = onReachable }
    }

    func testOKAndInvalidRemoveTheBatch() async {
        for result: Result<ListenEventsReply, Error> in [
            .success(ListenEventsReply(accepted: 1, duplicates: 0, rejected: 1)),
            .failure(APIError.invalid("x")),
        ] {
            try? FileManager.default.removeItem(at: file)
            let api = FakeAPI()
            api.listenResults = [result]
            let q = queue(api)
            q.enqueue(Self.events(1...3))
            await q.flush()
            XCTAssertEqual(q.pending, [])
            XCTAssertEqual(api.listenSent.count, 1)
        }
    }

    func testRateLimitServerAndTransportKeepTheEvents() async {
        for error in [APIError.rateLimited, .server(503), .transport, .server(500)] {
            try? FileManager.default.removeItem(at: file)
            let api = FakeAPI()
            api.listenResults = [.failure(error)]
            let q = queue(api)
            q.enqueue(Self.events(1...3))
            await q.flush()
            XCTAssertEqual(q.pending.count, 3, "\(error)")
            XCTAssertEqual(api.listenSent.count, 1, "stops until the next trigger")
        }
    }

    func testNotFoundAndNotSignedInClearTheQueue() async {
        for error in [APIError.notFound, .notSignedIn] {
            let api = FakeAPI()
            api.listenResults = [.failure(error)]
            let q = queue(api)
            q.enqueue(Self.events(1...3))
            await q.flush()
            XCTAssertEqual(q.pending, [])
            XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
        }
    }

    func testBatchesOfAtMost100OldestFirst() async {
        let api = FakeAPI()
        let q = queue(api)
        await q.enqueueStartingFlush(Self.events(1...250))?.value
        XCTAssertEqual(q.pending, [])
        let all = api.listenSent.flatMap { $0 }
        XCTAssertEqual(all.map(\.positionMs), Array(1...250))
        XCTAssertTrue(api.listenSent.allSatisfy { $0.count <= 100 })
        XCTAssertEqual(api.listenSent.map(\.count), [100, 100, 50])
    }

    func testTheCapIs1000AndDropsTheOldest() async {
        let api = FakeAPI()
        api.listenResults = [.failure(APIError.transport)]
        let q = queue(api)
        await q.enqueueStartingFlush(Self.events(1...900))?.value
        await q.enqueueStartingFlush(Self.events(901...1100))?.value
        XCTAssertEqual(q.pending.count, 1000)
        XCTAssertEqual(q.pending.first?.positionMs, 101)
        XCTAssertEqual(q.pending.last?.positionMs, 1100)
    }

    func testANewInstanceSeesThePersistedEvents() {
        let api = FakeAPI()
        api.listenResults = [.failure(APIError.transport)]
        let first = queue(api)
        first.enqueue(Self.events(1...5))
        let second = queue(api)
        XCTAssertEqual(second.pending, Self.events(1...5))
        let values = try? file.resourceValues(forKeys: [.isExcludedFromBackupKey])
        XCTAssertEqual(values?.isExcludedFromBackup, true)
    }

    func testOnlyOneFlushRunsAtATime() async {
        let api = FakeAPI()
        let gate = AsyncGate()
        api.listenHook = { await gate.wait() }
        let q = queue(api)
        q.enqueue(Self.events(1...3))
        let first = Task { await q.flush() }
        await gate.waitUntilWaiting()
        await q.flush()   // returns at once: one is already running
        XCTAssertEqual(api.listenSent.count, 1)
        gate.open()
        await first.value
        XCTAssertEqual(api.listenSent.count, 1)
        XCTAssertEqual(q.pending, [])
    }

    func testEveryTriggerStartsAFlush() async {
        let api = FakeAPI()
        let reach = FakeReachability()
        let q = queue(api, reachability: reach)

        // 19 events: below the threshold, nothing is sent.
        XCTAssertNil(q.enqueueStartingFlush(Self.events(1...19)))
        XCTAssertEqual(api.listenSent.count, 0)
        // The 20th brings it to the threshold.
        await q.enqueueStartingFlush([Self.event(20)])?.value
        XCTAssertEqual(api.listenSent.count, 1)

        q.enqueue([Self.event(21)])
        await q.didPause().value
        XCTAssertEqual(api.listenSent.count, 2)

        q.enqueue([Self.event(22)])
        await q.didEnterBackground().value
        XCTAssertEqual(api.listenSent.count, 3)

        q.enqueue([Self.event(23)])
        await q.didLaunch().value
        XCTAssertEqual(api.listenSent.count, 4)

        q.enqueue([Self.event(24)])
        reach.handler?()
        await q.lastFlushTask?.value
        XCTAssertEqual(api.listenSent.count, 5)
        XCTAssertEqual(q.pending, [])
    }
}

/// Holds a call until `open()`, and lets a test wait until a call is held.
final class AsyncGate: @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<Void, Never>?
    private var opened = false

    func wait() async {
        await withCheckedContinuation { (c: CheckedContinuation<Void, Never>) in
            let resume = lock.withLock { () -> Bool in
                if opened { return true }
                continuation = c
                return false
            }
            if resume { c.resume() }
        }
    }

    func waitUntilWaiting() async {
        while lock.withLock({ continuation == nil }) { await Task.yield() }
    }

    func open() {
        let c = lock.withLock { () -> CheckedContinuation<Void, Never>? in
            opened = true
            defer { continuation = nil }
            return continuation
        }
        c?.resume()
    }
}
