import Foundation

/// The app-wide pieces the player needs, made once in EarbriefApp.
@MainActor
final class PlayerServices {
    let api: any EarbriefAPI
    let queue: ListenQueue
    let downloads: DownloadStore

    init(api: any EarbriefAPI, queue: ListenQueue, downloads: DownloadStore) {
        self.api = api
        self.queue = queue
        self.downloads = downloads
    }

    /// The player that is open now, if any; one at a time.
    private var current: PlayerModel?

    /// The player screen appeared: it becomes the current player, replacing (closing) any other.
    func activate(_ model: PlayerModel) {
        if let current, current !== model { current.close() }
        current = model
    }

    /// The player screen was popped off the stack.
    func closeCurrent() {
        current?.close()
        current = nil
    }

    func makeModel(episodeID: Int) -> PlayerModel {
        PlayerModel(
            episodeID: episodeID, api: api, player: AVPlayerAdapter(), sink: queue,
            downloads: downloads, nowPlaying: SystemNowPlaying(), remote: SystemRemoteCommands(),
            makeTracker: { detail in
                ListenTracker(
                    chapters: detail.segments.map { ($0.start, $0.end) }, episodeID: detail.id,
                    now: { Date() }, makeID: { UUID() })
            })
    }

    /// The session is live: flush what is waiting, and flush whenever the network returns.
    func sessionBegan(reachability: (any Reachability)?) {
        guard !began else { return }
        began = true
        if let reachability { queue.monitor(reachability) }
        queue.didLaunch()
    }
    private var began = false

    /// Sign-out and account deletion: the queue and every download go.
    /// The open player closes first, so the events it makes are cleared with the rest.
    func clearLocalData() {
        closeCurrent()
        began = false
        queue.clear()
        downloads.removeAll()
    }
}
