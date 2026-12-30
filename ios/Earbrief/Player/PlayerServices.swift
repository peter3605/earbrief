import Foundation
import Observation

/// The app-wide pieces the player needs, made once in EarbriefApp, and the one current player
/// (EAR-B49, decision 0038): it belongs to the app, not to a screen.
@MainActor
@Observable
final class PlayerServices {
    let api: any EarbriefAPI
    let queue: ListenQueue
    let downloads: DownloadStore
    /// What HomeView hands to `sessionBegan`; nil where nothing must touch the network.
    let reachability: (any Reachability)?
    /// What was last loaded, kept for when there is no network.
    let saved: SavedEpisodes
    /// The clock the day headings are worked out from; the sample screens fix it.
    let now: @MainActor () -> Date
    /// Goes up each time the network comes back.
    private(set) var networkReturns = 0
    @ObservationIgnored private var watchingReturns = false

    private let makeAudioPlayer: @MainActor () -> any AudioPlayer
    private let makeNowPlaying: @MainActor () -> any NowPlaying
    private let makeRemote: @MainActor () -> any RemoteCommands

    init(
        api: any EarbriefAPI, queue: ListenQueue, downloads: DownloadStore,
        reachability: (any Reachability)? = NetworkReachability(), saved: SavedEpisodes? = nil,
        now: @escaping @MainActor () -> Date = { Date() },
        makeAudioPlayer: @escaping @MainActor () -> any AudioPlayer = { AVPlayerAdapter() },
        makeNowPlaying: @escaping @MainActor () -> any NowPlaying = { SystemNowPlaying() },
        makeRemote: @escaping @MainActor () -> any RemoteCommands = { SystemRemoteCommands() }
    ) {
        self.api = api
        self.queue = queue
        self.downloads = downloads
        self.reachability = reachability
        self.saved = saved ?? SavedEpisodes(fileURL: nil, downloads: downloads)
        self.now = now
        self.makeAudioPlayer = makeAudioPlayer
        self.makeNowPlaying = makeNowPlaying
        self.makeRemote = makeRemote
    }

    /// The loaded or loading player, if any; one at a time, held until it is closed.
    private(set) var current: PlayerModel?
    /// Whether the Now playing cover is up.
    var isNowPlayingShown = false

    /// Whether the phone has a network now; true where nothing watches it.
    var hasNetwork: Bool { reachability?.isReachable ?? true }

    /// Shows Now playing for an episode. The current episode keeps its player as it is (and loads
    /// again if its first load failed); any other closes the current one and starts a new one.
    /// With `atStory` (a story's segment id) it plays from that story.
    /// The returned task is the load, for tests to wait on.
    @discardableResult
    func open(episodeID: Int, atStory segmentID: Int? = nil) -> Task<Void, Never> {
        isNowPlayingShown = true
        if let current, current.episodeID == episodeID {
            if let segmentID { return Task { await current.playStory(segmentID) } }
            return Task { await current.open() }
        }
        current?.close()
        let model = makeModel(episodeID: episodeID)
        if let segmentID { model.startStory = segmentID }
        current = model
        return Task { await model.open() }
    }

    /// Ends the current player: its `stop` is sent and every control of it goes dead.
    func closeCurrent() {
        current?.close()
        current = nil
        isNowPlayingShown = false
    }

    private func makeModel(episodeID: Int) -> PlayerModel {
        PlayerModel(
            episodeID: episodeID, api: api, player: makeAudioPlayer(), sink: queue,
            downloads: downloads, nowPlaying: makeNowPlaying(), remote: makeRemote(), saved: saved,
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
        if let reachability {
            queue.monitor(reachability)
            if !watchingReturns {
                watchingReturns = true
                reachability.onReturn { [weak self] in
                    Task { @MainActor in self?.networkReturns += 1 }
                }
            }
        }
        queue.didLaunch()
    }
    @ObservationIgnored private var began = false

    /// Sign-out and account deletion: the queue and every download go.
    /// The open player closes first, so the events it makes are cleared with the rest.
    func clearLocalData() {
        closeCurrent()
        began = false
        queue.clear()
        downloads.removeAll()
        saved.clear()
    }
}
