// Episodes kept on the phone for offline listening (spec: listen-events.md, "Downloads"). Files
// live in Application Support/Episodes/<id>.mp3, excluded from backup. The audio URL carries the
// media signature, so it is used for the request and never stored or logged (EI-8).
import Foundation
import Observation

enum DownloadState: Equatable, Sendable {
    case none
    case downloading(Double)
    case downloaded
    case failed(String)
}

@MainActor
@Observable
final class DownloadStore {
    static let failedSentence = "Couldn't download this episode. Try again."

    private(set) var states: [Int: DownloadState] = [:]

    private let directory: URL
    private let session: URLSession
    /// Moves on every `removeAll()`, so a download that was running or about to start then knows it
    /// is stale.
    private(set) var generation = 0
    private var tasks: [Int: Task<Void, Never>] = [:]

    /// `directory` is `Episodes` in Application Support in the app.
    init(directory: URL, session: URLSession = .shared) {
        self.directory = directory
        self.session = session
    }

    static func defaultDirectory() -> URL {
        ListenQueue.applicationSupport().appendingPathComponent("Episodes", isDirectory: true)
    }

    private func fileURL(_ id: Int) -> URL { directory.appendingPathComponent("\(id).mp3") }

    func state(for id: Int) -> DownloadState {
        if let state = states[id] { return state }
        return FileManager.default.fileExists(atPath: fileURL(id).path) ? .downloaded : .none
    }

    /// The file to play instead of streaming, when the episode is downloaded.
    func localURL(for id: Int) -> URL? {
        let url = fileURL(id)
        return FileManager.default.fileExists(atPath: url.path) ? url : nil
    }

    func download(episodeID id: Int, from audioURL: String) async {
        guard let url = URL(string: audioURL) else {
            states[id] = .failed(Self.failedSentence)
            return
        }
        if case .downloading = state(for: id) { return }
        states[id] = .downloading(0)
        let started = generation
        let task = Task { await self.run(id, url, started) }
        tasks[id] = task
        await task.value
        if generation == started { tasks[id] = nil }
    }

    /// One download. When `removeAll()` ran meanwhile (`generation` moved on) it deletes its
    /// temporary file and changes nothing.
    private func run(_ id: Int, _ url: URL, _ started: Int) async {
        do {
            let progress = DownloadProgress { [weak self] fraction in
                Task { @MainActor in
                    if case .downloading? = self?.states[id] { self?.states[id] = .downloading(fraction) }
                }
            }
            let (temp, response) = try await session.download(from: url, delegate: progress)
            guard generation == started else {
                try? FileManager.default.removeItem(at: temp)
                return
            }
            guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
                try? FileManager.default.removeItem(at: temp)
                states[id] = .failed(Self.failedSentence)
                return
            }
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            var destination = fileURL(id)
            try? FileManager.default.removeItem(at: destination)
            try FileManager.default.moveItem(at: temp, to: destination)
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try destination.setResourceValues(values)
            states[id] = .downloaded
        } catch is URLError {
            if generation == started { states[id] = .failed(AuthModel.sentence(for: APIError.transport)) }
        } catch {
            if generation == started { states[id] = .failed(Self.failedSentence) }
        }
    }

    func remove(episodeID id: Int) {
        try? FileManager.default.removeItem(at: fileURL(id))
        states[id] = DownloadState.none
    }

    /// Sign-out and account deletion: every file goes.
    func removeAll() {
        generation += 1
        for task in tasks.values { task.cancel() }
        tasks = [:]
        try? FileManager.default.removeItem(at: directory)
        states = [:]
    }
}

/// Reports the fraction of a download, for the progress bar.
private final class DownloadProgress: NSObject, URLSessionDownloadDelegate, @unchecked Sendable {
    private let report: @Sendable (Double) -> Void
    init(_ report: @escaping @Sendable (Double) -> Void) { self.report = report }

    func urlSession(
        _ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData bytesWritten: Int64,
        totalBytesWritten: Int64, totalBytesExpectedToWrite: Int64
    ) {
        guard totalBytesExpectedToWrite > 0 else { return }
        report(Double(totalBytesWritten) / Double(totalBytesExpectedToWrite))
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {}
}
