// The app's pending listening events: kept on disk, sent in batches when there is a reason to,
// and dropped only when the server has taken, refused or can no longer be asked (spec:
// listen-events.md, "ListenQueue"). A failure here never reaches playback (EI-11), and nothing
// logs an event or a token (EI-8).
import Foundation
import Network

/// Tells the queue when the network comes back. Behind a protocol so a test can drive it.
protocol Reachability: Sendable {
    /// Calls `onReachable` each time the network becomes reachable.
    func start(_ onReachable: @escaping @Sendable () -> Void)
}

final class NetworkReachability: Reachability, @unchecked Sendable {
    private let monitor = NWPathMonitor()

    func start(_ onReachable: @escaping @Sendable () -> Void) {
        monitor.pathUpdateHandler = { path in
            if path.status == .satisfied { onReachable() }
        }
        monitor.start(queue: DispatchQueue(label: "earbrief.reachability"))
    }
}

/// What the player needs from the queue.
protocol ListenEventSink: Sendable {
    func enqueue(_ events: [ListenEvent])
    /// Playback paused or stopped: a flush trigger.
    @discardableResult
    func didPause() -> Task<Void, Never>
}

final class ListenQueue: ListenEventSink, @unchecked Sendable {
    static let maxCount = 1000
    static let batchSize = 100
    static let flushThreshold = 20

    private let api: any EarbriefAPI
    private let fileURL: URL
    private let lock = NSLock()
    private var events: [ListenEvent]
    private var flushing = false
    private var monitoring = false
    private var monitored: (any Reachability)?
    private var lastTask: Task<Void, Never>?

    /// `fileURL` is `listen-queue.json` in Application Support in the app.
    init(api: any EarbriefAPI, fileURL: URL, reachability: (any Reachability)? = nil) {
        self.api = api
        self.fileURL = fileURL
        events = Self.read(fileURL)
        if let reachability { monitor(reachability) }
    }

    /// Starts a flush each time the network returns. Once only: later calls do nothing.
    func monitor(_ reachability: any Reachability) {
        let first = lock.withLock { () -> Bool in
            defer { monitoring = true }
            if !monitoring { monitored = reachability }
            return !monitoring
        }
        guard first else { return }
        reachability.start { [weak self] in _ = self?.didBecomeReachable() }
    }

    /// The default place: Application Support/listen-queue.json.
    static func defaultFileURL() -> URL {
        applicationSupport().appendingPathComponent("listen-queue.json")
    }

    static func applicationSupport() -> URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
    }

    var pending: [ListenEvent] { lock.withLock { events } }

    // MARK: adding

    /// Adds events, drops the oldest past 1,000, and starts a flush when 20 or more are waiting.
    func enqueue(_ new: [ListenEvent]) { _ = enqueueStartingFlush(new) }

    /// As `enqueue`, returning the flush it started (nil when none) so a test can wait for it.
    @discardableResult
    func enqueueStartingFlush(_ new: [ListenEvent]) -> Task<Void, Never>? {
        guard !new.isEmpty else { return nil }
        let count = lock.withLock { () -> Int in
            events.append(contentsOf: new)
            if events.count > Self.maxCount { events.removeFirst(events.count - Self.maxCount) }
            save()
            return events.count
        }
        return count >= Self.flushThreshold ? startFlush() : nil
    }

    // MARK: triggers

    /// Each starts a flush and returns it so a test can wait for it.
    @discardableResult func didPause() -> Task<Void, Never> { startFlush() }
    @discardableResult func didEnterBackground() -> Task<Void, Never> { startFlush() }
    @discardableResult func didLaunch() -> Task<Void, Never> { startFlush() }
    @discardableResult func didBecomeReachable() -> Task<Void, Never> { startFlush() }

    /// The most recent flush a trigger started, so a test can wait for it.
    var lastFlushTask: Task<Void, Never>? { lock.withLock { lastTask } }

    private func startFlush() -> Task<Void, Never> {
        let task = Task { await self.flush() }
        lock.withLock { lastTask = task }
        return task
    }

    // MARK: sending

    /// Sends batches of at most 100, oldest first, until the queue is empty or a send fails. Only
    /// one flush runs at a time; a second call returns at once.
    func flush() async {
        guard lock.withLock({ () -> Bool in
            if flushing { return false }
            flushing = true
            return true
        }) else { return }
        defer { lock.withLock { flushing = false } }

        while true {
            let batch = lock.withLock { Array(events.prefix(Self.batchSize)) }
            if batch.isEmpty { return }
            do {
                _ = try await api.sendListenEvents(batch)
                remove(batch)
            } catch APIError.invalid {
                remove(batch)
            } catch APIError.notFound, APIError.notSignedIn {
                clear()
                return
            } catch {
                // 429, 5xx, transport, or anything unexpected: keep everything, try at the next
                // trigger.
                return
            }
        }
    }

    /// Forgets everything (sign-out, account deletion, a session the server no longer knows).
    func clear() {
        lock.withLock {
            events = []
            try? FileManager.default.removeItem(at: fileURL)
        }
    }

    // MARK: storage

    private func remove(_ batch: [ListenEvent]) {
        let ids = Set(batch.map(\.id))
        lock.withLock {
            events.removeAll { ids.contains($0.id) }
            save()
        }
    }

    /// Callers hold the lock.
    private func save() {
        do {
            try FileManager.default.createDirectory(
                at: fileURL.deletingLastPathComponent(), withIntermediateDirectories: true)
            try JSONEncoder().encode(events).write(to: fileURL, options: .atomic)
            var url = fileURL
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try url.setResourceValues(values)
        } catch {
            // Disk trouble costs the persistence, not the listening.
        }
    }

    private static func read(_ url: URL) -> [ListenEvent] {
        guard let data = try? Data(contentsOf: url),
              let stored = try? JSONDecoder().decode([ListenEvent].self, from: data)
        else { return [] }
        return Array(stored.suffix(maxCount))
    }
}
