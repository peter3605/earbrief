// What Today and Earlier show, loaded once for both (EAR-B50). It starts from the saved copy, so
// something is on screen with no network, and keeps what it has when a load fails.
import Foundation
import Observation

@MainActor
@Observable
final class EpisodesModel {
    static let emptySentence = "No episodes yet. Your first one will appear here when it’s ready."

    private(set) var episodes: [Episode] = []
    /// The date whose episode was due and not made.
    private(set) var missed: String?
    /// True once a list has loaded.
    private(set) var loaded = false
    /// True when there is a list to show: a loaded one, or the saved one.
    private(set) var hasList = false
    private(set) var message: String?
    /// The last list load's failure, and whether the phone had a network then.
    private(set) var failure: APIError?
    private(set) var failedWithNetwork = true
    /// The newest episode's details, for its story titles.
    private(set) var newestDetail: EpisodeDetail?

    /// Runs first in every load: the app re-checks a sign-in made from the saved copy.
    var beforeLoad: (@MainActor () async -> Void)?

    private let api: any EarbriefAPI
    private let saved: SavedEpisodes?
    private let hasNetwork: @MainActor () -> Bool
    private var inFlight: Task<Void, Never>?

    init(
        api: any EarbriefAPI, saved: SavedEpisodes? = nil,
        hasNetwork: @escaping @MainActor () -> Bool = { true }
    ) {
        self.api = api
        self.saved = saved
        self.hasNetwork = hasNetwork
        if let list = saved?.list {
            episodes = list.episodes
            missed = list.missed
            hasList = true
            newestDetail = list.episodes.first.flatMap { saved?.detail($0.id) }
        }
    }

    /// The sentence for an empty list, once loaded.
    var emptyMessage: String? { loaded && episodes.isEmpty ? Self.emptySentence : nil }

    /// The listener's date now.
    func today(me: Me, now: Date) -> String {
        DayWords.today(now, timeZone: me.listener?.timeZone ?? TimeZone.current.identifier)
    }

    func todayState(today: String, onPhone: (Int) -> Bool) -> TodayState {
        TodayState.make(
            hasList: hasList, episodes: episodes, missed: missed, failure: failure,
            hasNetwork: failedWithNetwork, today: today, onPhone: onPhone)
    }

    /// What Earlier lists: all but the episode Today's episode screen is showing.
    func earlier(today: String, onPhone: (Int) -> Bool) -> [Episode] {
        guard case .episode(let shown, _) = todayState(today: today, onPhone: onPhone) else {
            return episodes
        }
        return episodes.filter { $0.id != shown.id }
    }

    /// One at a time: a second call while one is running waits for it instead of asking again.
    func load() async {
        if let inFlight {
            await inFlight.value
            return
        }
        // Its own task, so a screen that goes away does not cancel the request.
        let task = Task { await self.fetch() }
        inFlight = task
        await task.value
        inFlight = nil
    }

    private func fetch() async {
        await beforeLoad?()
        let ticket = saved?.ticket
        let list: EpisodeList
        do {
            list = try await api.episodeList()
        } catch {
            message = AuthModel.sentence(for: error)
            failure = error as? APIError ?? .decoding
            failedWithNetwork = hasNetwork()
            return
        }
        if let ticket { saved?.save(list: list, ticket: ticket) }
        episodes = list.episodes
        missed = list.missed
        loaded = true
        hasList = true
        message = nil
        failure = nil

        guard let newest = list.episodes.first else {
            newestDetail = nil
            return
        }
        if newestDetail?.id != newest.id { newestDetail = saved?.detail(newest.id) }
        if let detail = try? await api.episode(id: newest.id) {
            if let ticket { saved?.save(detail: detail, ticket: ticket) }
            newestDetail = detail
        }
    }
}
