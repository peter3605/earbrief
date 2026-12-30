// The chosen topics. Sign-up ticks them and saves once; Your mix saves each tap as it is made
// (docs/specs/ios-app.md, "Your mix and Settings").
import Foundation
import Observation

@MainActor
@Observable
final class TopicsModel {
    static let noTopics = "Pick at least one topic."
    static let savedWord = "Saved."
    static let notSaved = "That change wasn't saved."

    private(set) var topics: [Topic] = []
    /// What is shown.
    private(set) var chosen: Set<String> = []
    /// What the server last confirmed.
    private(set) var saved: Set<String> = []
    /// Under the chips: a save that failed, or a choice that was refused.
    private(set) var message: String?
    /// The topics could not be loaded.
    private(set) var loadError: String?
    private(set) var isWorking = false
    private(set) var loaded = false
    /// The saves still to be made, so a test can wait for them.
    private(set) var saving: Task<Void, Never>?

    private let api: any EarbriefAPI
    private let isLive: @MainActor () -> Bool
    private let announce: Announce
    private var isSaving = false
    private var taps = 0

    init(
        api: any EarbriefAPI, isLive: @escaping @MainActor () -> Bool = { true },
        announce: @escaping Announce = Announcer.post
    ) {
        self.api = api
        self.isLive = isLive
        self.announce = announce
    }

    var canSave: Bool { !chosen.isEmpty && !isWorking }

    func load() async {
        let asked = taps
        let wasSaving = isSaving
        do {
            let fresh = try await api.topics()
            topics = fresh
            loaded = true
            loadError = nil
            // A reply made before a tap, or while a save was on its way, may hold the old choice.
            guard taps == asked, !wasSaving, !isSaving else { return }
            chosen = Set(fresh.filter(\.chosen).map(\.key))
            saved = chosen
        } catch {
            loadError = AuthModel.sentence(for: error)
        }
    }

    func toggle(_ key: String) {
        if chosen.contains(key) { chosen.remove(key) } else { chosen.insert(key) }
    }

    /// A new tick on sign-up makes the last sentence old.
    func clearMessage() { message = nil }

    /// A tap on Your mix: shown at once and saved. One request is out at a time; what is tapped
    /// meanwhile is sent after it, as one list.
    func tap(_ key: String) {
        message = nil
        guard chosen != [key] else {
            show(Self.noTopics)
            return
        }
        toggle(key)
        taps += 1
        guard !isSaving else { return }
        isSaving = true
        let first = chosen
        saving = Task { await send(first) }
    }

    private func send(_ first: Set<String>) async {
        defer { isSaving = false }
        var next = first
        while next != saved, isLive() {
            do {
                _ = try await api.setTopics(keys(next))
            } catch {
                guard isLive() else { return }
                chosen = saved
                show("\(Self.notSaved) \(AuthModel.sentence(for: error))")
                return
            }
            guard isLive() else { return }
            saved = next
            if chosen == saved { announce(Self.savedWord) }
            next = chosen
        }
    }

    /// Sign-up's one save. Returns true when the server took the choice.
    @discardableResult
    func save() async -> Bool {
        guard !chosen.isEmpty else {
            message = Self.noTopics
            return false
        }
        isWorking = true
        defer { isWorking = false }
        do {
            _ = try await api.setTopics(keys(chosen))
            saved = chosen
            message = nil
            return true
        } catch APIError.invalid("no_topics") {
            message = Self.noTopics
        } catch {
            message = AuthModel.sentence(for: error)
        }
        return false
    }

    /// In the order the server lists the topics.
    private func keys(_ set: Set<String>) -> [String] { topics.map(\.key).filter(set.contains) }

    private func show(_ sentence: String) {
        message = sentence
        announce(sentence)
    }
}
