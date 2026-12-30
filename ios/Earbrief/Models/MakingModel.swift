// Today before the first episode (EAR-B50): the server's sentence about it, the chosen topics, and
// the list again once it is published.
import Foundation
import Observation

@MainActor
@Observable
final class MakingModel {
    let first: FirstEpisodeModel
    /// The chosen topics, in the API's order. Empty when they did not load.
    private(set) var chosen: [Topic] = []

    private let api: any EarbriefAPI
    private let episodes: EpisodesModel

    init(
        api: any EarbriefAPI, episodes: EpisodesModel,
        sleep: @escaping @MainActor (Duration) async throws -> Void = { try await Task.sleep(for: $0) }
    ) {
        self.api = api
        self.episodes = episodes
        first = FirstEpisodeModel(api: api, sleep: sleep)
    }

    private var isBeingMade: Bool { first.state == "queued" || first.state == "running" }

    var title: String { isBeingMade ? "Making your first episode" : "Your first episode" }
    /// As sent; a failed check's sentence only when nothing has been said yet.
    var message: String? { first.message ?? first.error }
    var mixTitle: String { isBeingMade ? "Change your mix while you wait" : "Change your mix" }

    /// Run from the view's `.task`, so leaving the tab stops the checks.
    func run() async {
        if let topics = try? await api.topics() { chosen = topics.filter(\.chosen) }
        await first.run()
        if first.state == "published" && !Task.isCancelled { await episodes.load() }
    }
}
