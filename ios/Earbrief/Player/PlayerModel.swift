// What the player screen shows and does (spec: listen-events.md, "Player and now-playing"). All
// the rules live here and in ListenTracker, against the `AudioPlayer` protocol, so tests play
// nothing. Nothing logs the audio URL, a token or an event (EI-8), and a failing event queue never
// touches playback (EI-11).
import Foundation
import Observation

@MainActor
@Observable
final class PlayerModel {
    static let speeds: [Double] = [1, 1.25, 1.5, 2]
    static let backSeconds = 15.0
    static let forwardSeconds = 30.0
    /// "Previous" restarts the chapter when more than this far into it.
    static let restartAfter = 3.0

    private(set) var detail: EpisodeDetail?
    private(set) var isLoading = false
    private(set) var isPlaying = false
    private(set) var position = 0.0
    private(set) var rate = 1.0
    /// The sentence for the last failure, for the view to show.
    private(set) var message: String?
    /// Thumbs the listener has set or the server reported, by segment id.
    private(set) var ratings: [Int: Int] = [:]
    /// Whether the loaded audio is the downloaded file.
    private(set) var playingLocalFile = false
    /// The story whose sources and why are up; it stays put as playback moves on.
    var sourcesStory: Segment?

    let episodeID: Int
    private let api: any EarbriefAPI
    private let player: any AudioPlayer
    private let sink: any ListenEventSink
    private let downloads: DownloadStore
    private let nowPlaying: any NowPlaying
    private let remote: any RemoteCommands
    private let saved: SavedEpisodes?
    /// The segment id of the story to start at, for a load still to come.
    var startStory: Int?
    private let makeTracker: (EpisodeDetail) -> ListenTracker
    private var tracker: ListenTracker?
    private var closed = false
    /// The system paused playback (an interruption or unplugged headphones), so it may resume.
    private var pausedBySystem = false
    /// The stream failed after a good load: the next play fetches the episode again.
    private var needsReload = false
    /// Whether the reload should play when it lands; a pause meanwhile says no.
    private var playAfterReload = false
    /// The reload in flight, for tests to wait on.
    private(set) var reloading: Task<Void, Never>?
    /// An update the jump guard dropped, kept so a second one that agrees with it resyncs.
    private var droppedUpdate: Double?

    init(
        episodeID: Int, api: any EarbriefAPI, player: any AudioPlayer, sink: any ListenEventSink,
        downloads: DownloadStore, nowPlaying: any NowPlaying, remote: any RemoteCommands,
        saved: SavedEpisodes? = nil,
        makeTracker: @escaping (EpisodeDetail) -> ListenTracker
    ) {
        self.episodeID = episodeID
        self.api = api
        self.player = player
        self.sink = sink
        self.downloads = downloads
        self.nowPlaying = nowPlaying
        self.remote = remote
        self.saved = saved
        self.makeTracker = makeTracker
    }

    var segments: [Segment] { detail?.segments ?? [] }

    var duration: Double {
        if let end = segments.last?.end { return max(end, Double(detail?.durationSeconds ?? 0)) }
        return Double(detail?.durationSeconds ?? 0)
    }

    var currentChapter: Int {
        tracker?.chapter(at: position) ?? 0
    }

    // MARK: opening

    /// Loads the episode and starts it, from the downloaded file when there is one.
    func open() async {
        if needsReload {
            await reload().value
            return
        }
        guard detail == nil, !isLoading else { return }
        isLoading = true
        message = nil
        defer { isLoading = false }
        let loaded: EpisodeDetail
        do {
            loaded = try await fetchDetail()
        } catch {
            message = AuthModel.sentence(for: error)
            // The tap this load was for is over: a later play starts at the usual place.
            startStory = nil
            return
        }
        guard !closed else { return }
        guard let source = source(for: loaded) else {
            startStory = nil
            return
        }
        detail = loaded
        tracker = makeTracker(loaded)
        for segment in loaded.segments {
            if let id = segment.segmentID, let rating = segment.rating { ratings[id] = rating }
        }
        wire()
        player.load(source)
        player.setRate(rate)
        // Before `play()`, so the one `start` is for this story.
        if let start = takeStartStory() {
            position = start
            player.seek(to: start)
        }
        play()
    }

    /// Plays from a story: jumps there if loaded, else starts there when the load lands.
    func playStory(_ segmentID: Int) async {
        // Still to load, or to load again after a failed stream: the load starts there, so its one
        // `start` is for this story and nothing is sent for the old place.
        guard detail != nil, !needsReload else {
            startStory = segmentID
            await open()
            return
        }
        guard let index = segments.firstIndex(where: { $0.segmentID == segmentID }) else { return }
        jump(toChapter: index)
        play()
    }

    /// Where the awaited story starts, if one is awaited and the episode has it; then none is.
    private func takeStartStory() -> Double? {
        defer { startStory = nil }
        guard let startStory else { return nil }
        return segments.first { $0.segmentID == startStory }?.start
    }

    /// The episode from the server, or from the saved copy when the server cannot be reached and
    /// the episode is on this phone.
    private func fetchDetail() async throws -> EpisodeDetail {
        let ticket = saved?.ticket
        do {
            let loaded = try await api.episode(id: episodeID)
            if let ticket { saved?.save(detail: loaded, ticket: ticket) }
            return loaded
        } catch let error as APIError where error.isUnreachable {
            guard downloads.localURL(for: episodeID) != nil, let kept = saved?.detail(episodeID) else {
                throw error
            }
            return kept
        }
    }

    /// The downloaded file when there is one, else the stream.
    private func source(for loaded: EpisodeDetail) -> URL? {
        if let local = downloads.localURL(for: loaded.id) {
            playingLocalFile = true
            return local
        }
        if let streamed = URL(string: loaded.audioURL) {
            playingLocalFile = false
            return streamed
        }
        message = AuthModel.sentence(for: APIError.decoding)
        return nil
    }

    /// The signed audio URL may have expired, so a failed stream starts over from a fresh fetch.
    /// The tracker is kept: it is the same listen.
    @discardableResult
    private func reload() -> Task<Void, Never> {
        playAfterReload = true
        if let reloading { return reloading }
        isLoading = true
        message = nil
        let task = Task { await self.fetchAgain() }
        reloading = task
        return task
    }

    private func fetchAgain() async {
        defer {
            isLoading = false
            reloading = nil
        }
        let loaded: EpisodeDetail
        do {
            loaded = try await fetchDetail()
        } catch {
            message = AuthModel.sentence(for: error)
            startStory = nil
            return
        }
        guard !closed, let source = source(for: loaded) else {
            startStory = nil
            return
        }
        detail = loaded
        needsReload = false
        if let start = takeStartStory() { position = start }
        player.load(source)
        player.setRate(rate)
        player.seek(to: position)
        if playAfterReload { play() }
    }

    private func wire() {
        player.onTime = { [weak self] seconds in self?.timeUpdated(seconds) }
        player.onEnded = { [weak self] in self?.itemEnded() }
        player.onFailed = { [weak self] in self?.playbackFailed() }
        player.onSystemPause = { [weak self] resumable in
            guard let self else { return }
            self.playAfterReload = false
            guard self.isPlaying else { return }
            self.pause()
            self.pausedBySystem = resumable
        }
        player.onSystemResume = { [weak self] in
            guard let self, self.pausedBySystem else { return }
            self.play()
        }
        remote.install { [weak self] command in self?.handle(command) }
    }

    // MARK: controls

    func play() {
        guard detail != nil, !isPlaying, !closed else { return }
        if needsReload {
            reload()
            return
        }
        pausedBySystem = false
        droppedUpdate = nil
        if duration > 0, position >= duration {
            // Played to the end: start again from the top.
            player.seek(to: 0)
            position = 0
        }
        isPlaying = true
        player.play()
        record(tracker?.resumed(at: position))
        updateNowPlaying()
    }

    func pause() {
        playAfterReload = false
        guard isPlaying, !closed else { return }
        pausedBySystem = false
        droppedUpdate = nil
        isPlaying = false
        player.pause()
        record(tracker?.paused(at: position))
        sink.didPause()
        updateNowPlaying()
    }

    func togglePlay() { isPlaying ? pause() : play() }

    func skipBack() { seek(to: position - Self.backSeconds) }
    func skipForward() { seek(to: position + Self.forwardSeconds) }

    func jump(toChapter index: Int) {
        guard segments.indices.contains(index) else { return }
        seek(to: segments[index].start)
    }

    func nextChapter() {
        jump(toChapter: currentChapter + 1)
    }

    func previousChapter() {
        let current = currentChapter
        guard segments.indices.contains(current) else { return }
        if position - segments[current].start > Self.restartAfter || current == 0 {
            jump(toChapter: current)
        } else {
            jump(toChapter: current - 1)
        }
    }

    /// The scrubber, the skips and the chapter jumps all come here.
    func seek(to seconds: Double) {
        guard detail != nil, !closed else { return }
        let target = min(max(0, seconds), duration)
        player.seek(to: target)
        record(tracker?.seeked(to: target))
        position = target
        droppedUpdate = nil
        updateNowPlaying()
    }

    func setRate(_ value: Double) {
        guard Self.speeds.contains(value), !closed else { return }
        rate = value
        player.setRate(value)
        updateNowPlaying()
    }

    /// The lock screen, headphones and CarPlay-style controls.
    func handle(_ command: RemoteCommand) {
        guard !closed else { return }
        switch command {
        case .play: play()
        case .pause: pause()
        case .toggle: togglePlay()
        case .skipBack: skipBack()
        case .skipForward: skipForward()
        case .nextChapter: nextChapter()
        case .previousChapter: previousChapter()
        case .seek(let seconds): seek(to: seconds)
        }
    }

    /// Another episode replaced this one, or the login ended.
    func close() {
        guard !closed else { return }
        closed = true
        droppedUpdate = nil
        if isPlaying { player.pause() }
        isPlaying = false
        record(tracker?.closed(at: position))
        sink.didPause()
        player.stop()
        remote.remove()
        nowPlaying.clear()
    }

    // MARK: from the player

    func timeUpdated(_ seconds: Double) {
        // A failed item's clock says nothing about where the listener is.
        guard !closed, !needsReload else { return }
        let limit = 0.5 * rate + 1
        if abs(seconds - position) <= limit {
            droppedUpdate = nil
        } else if let dropped = droppedUpdate, abs(seconds - dropped) <= limit {
            // Two dropped updates agree: the player really is here. Resync.
            droppedUpdate = nil
            let forward = seconds > position
            let before = currentChapter
            record(forward ? tracker?.played(to: seconds) : tracker?.seeked(to: seconds))
            position = seconds
            if currentChapter != before || !forward { updateNowPlaying() }
            return
        } else {
            // Not continuous playback (a stale update from before a seek): drop it, remember it.
            droppedUpdate = seconds
            return
        }
        let before = currentChapter
        position = seconds
        record(tracker?.played(to: seconds))
        if currentChapter != before { updateNowPlaying() }
    }

    func itemEnded() {
        guard isPlaying, !closed else { return }
        isPlaying = false
        droppedUpdate = nil
        position = duration
        record(tracker?.ended())
        sink.didPause()
        updateNowPlaying()
    }

    func playbackFailed() {
        guard !closed else { return }
        if isPlaying { pause() }
        needsReload = true
        message = AuthModel.sentence(for: APIError.transport)
    }

    // MARK: thumbs

    func canRate(chapter index: Int) -> Bool {
        segments.indices.contains(index) && segments[index].segmentID != nil
    }

    /// True when the chapter's segment came with a `why`. Reads the loaded episode only.
    func hasWhy(chapter index: Int) -> Bool {
        segments.indices.contains(index) && segments[index].why != nil
    }

    func rating(ofChapter index: Int) -> Int? {
        guard segments.indices.contains(index), let id = segments[index].segmentID else { return nil }
        return ratings[id]
    }

    /// Optimistic: shows the thumb now and puts the old rating back, with the sentence, if the
    /// server refuses. True when a new rating was saved.
    @discardableResult
    func rate(chapter index: Int, value: Int) async -> Bool {
        guard !closed, canRate(chapter: index), let segmentID = segments[index].segmentID else { return false }
        let before = ratings[segmentID]
        guard before != value else { return false }
        ratings[segmentID] = value
        message = nil
        do {
            _ = try await api.rate(episodeID: episodeID, segmentID: segmentID, rating: value)
            return true
        } catch {
            ratings[segmentID] = before
            message = AuthModel.sentence(for: error)
            return false
        }
    }

    // MARK: downloads

    var downloadState: DownloadState { downloads.state(for: episodeID) }

    func download() async {
        guard var detail, !closed else { return }
        let ticket = saved?.ticket
        let login = downloads.generation
        // Details from the saved copy have no link: ask for one.
        if detail.audioURL.isEmpty, let fresh = try? await api.episode(id: episodeID) {
            self.detail = fresh
            detail = fresh
        }
        // The login ended while asking: nothing of it goes to disk (EI-4).
        guard downloads.generation == login else { return }
        await downloads.download(episodeID: detail.id, from: detail.audioURL)
        if let ticket { saved?.save(detail: detail, ticket: ticket) }
    }

    func removeDownload() {
        downloads.remove(episodeID: episodeID)
        saved?.prune()
    }

    // MARK: private

    private func record(_ events: [ListenEvent]?) {
        guard let events, !events.isEmpty else { return }
        sink.enqueue(events)
    }

    private func updateNowPlaying() {
        guard let detail, !closed else { return }
        let chapter = segments.indices.contains(currentChapter) ? segments[currentChapter].title : ""
        nowPlaying.show(
            NowPlayingInfo(
                title: detail.title, chapter: chapter, elapsed: position, duration: duration,
                rate: isPlaying ? rate : 0))
    }
}
