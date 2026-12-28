import Foundation
import Observation

@MainActor
@Observable
final class EpisodesModel {
    static let emptySentence = "No episodes yet. Your first one will appear here when it’s ready."

    private(set) var episodes: [Episode] = []
    private(set) var loaded = false
    private(set) var message: String?

    private let api: any EarbriefAPI

    init(api: any EarbriefAPI) { self.api = api }

    /// The sentence for an empty list, once loaded.
    var emptyMessage: String? { loaded && episodes.isEmpty ? Self.emptySentence : nil }

    func load() async {
        do {
            episodes = try await api.episodes()
            loaded = true
            message = nil
        } catch {
            message = AuthModel.sentence(for: error)
        }
    }
}
