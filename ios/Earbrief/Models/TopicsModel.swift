// The topic list, shared by onboarding and the Topics tab.
import Foundation
import Observation

@MainActor
@Observable
final class TopicsModel {
    static let noTopics = "Pick at least one topic."

    private(set) var topics: [Topic] = []
    private(set) var chosen: Set<String> = []
    private(set) var message: String?
    private(set) var isWorking = false
    private(set) var loaded = false

    private let api: any EarbriefAPI

    init(api: any EarbriefAPI) { self.api = api }

    var canSave: Bool { !chosen.isEmpty && !isWorking }

    func load() async {
        do {
            topics = try await api.topics()
            chosen = Set(topics.filter(\.chosen).map(\.key))
            loaded = true
            message = nil
        } catch {
            message = AuthModel.sentence(for: error)
        }
    }

    func toggle(_ key: String) {
        if chosen.contains(key) { chosen.remove(key) } else { chosen.insert(key) }
    }

    /// Returns true when the server took the choice. `successMessage` is shown on success.
    @discardableResult
    func save(successMessage: String? = nil) async -> Bool {
        guard !chosen.isEmpty else {
            message = Self.noTopics
            return false
        }
        isWorking = true
        defer { isWorking = false }
        do {
            _ = try await api.setTopics(topics.map(\.key).filter(chosen.contains))
            message = successMessage
            return true
        } catch APIError.invalid("no_topics") {
            message = Self.noTopics
        } catch {
            message = AuthModel.sentence(for: error)
        }
        return false
    }

    func setMessage(_ text: String?) { message = text }
}
