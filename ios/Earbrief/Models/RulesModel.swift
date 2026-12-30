// "In your own words": what was typed, what it changed, and a switch for each change.
import Foundation
import Observation

/// One row under "In your own words", in the order the server lists what was said.
enum WordsRow: Identifiable, Equatable {
    case setting(preferenceID: Int, index: Int, text: String, active: Bool)
    /// Something said that changed nothing.
    case unread(preferenceID: Int, text: String)

    var id: String {
        switch self {
        case .setting(let preferenceID, let index, _, _): "\(preferenceID)-\(index)"
        case .unread(let preferenceID, _): "\(preferenceID)"
        }
    }

    /// A group from sign-up with nothing in it is left out.
    static func rows(_ groups: [RuleGroup]) -> [WordsRow] {
        groups.flatMap { group -> [WordsRow] in
            if group.rules.isEmpty {
                return group.fromSignup ? [] : [.unread(preferenceID: group.id, text: group.text)]
            }
            return group.rules.map {
                .setting(preferenceID: group.id, index: $0.index, text: $0.text, active: $0.active)
            }
        }
    }
}

@MainActor
@Observable
final class RulesModel {
    static let added = "Added."
    static let notRead =
        "Saved your words, but we couldn't turn them into a change. Try saying it another way."
    static let empty = "Type something first."
    static let tooLong = "That's too long. Shorten it and try again."
    static let maxText = 2000

    private(set) var groups: [RuleGroup] = []
    private(set) var loaded = false
    /// The list could not be loaded.
    private(set) var loadError: String?
    /// What the last Add or switch has to say.
    private(set) var message: String?
    private(set) var isWorking = false
    var draft = ""

    private let api: any EarbriefAPI
    private let isLive: @MainActor () -> Bool
    private let announce: Announce

    init(
        api: any EarbriefAPI, isLive: @escaping @MainActor () -> Bool = { true },
        announce: @escaping Announce = Announcer.post
    ) {
        self.api = api
        self.isLive = isLive
        self.announce = announce
    }

    var rows: [WordsRow] { WordsRow.rows(groups) }
    var canAdd: Bool { !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !isWorking }

    /// A reply that lands after the login ended changes nothing, here and below (EI-4).
    func load() async {
        do {
            let fresh = try await api.rules()
            guard isLive() else { return }
            groups = fresh
            loaded = true
            loadError = nil
        } catch {
            guard isLive() else { return }
            loadError = AuthModel.sentence(for: error)
        }
    }

    /// Optimistic: flips the switch now, and puts it back with the sentence if the server refuses.
    func toggle(preferenceID: Int, index: Int) async {
        guard let g = groups.firstIndex(where: { $0.id == preferenceID }),
              let r = groups[g].rules.firstIndex(where: { $0.index == index })
        else { return }
        let before = groups[g].rules[r].active
        setActive(g, r, !before)
        message = nil
        do {
            try await api.setRule(preferenceID: preferenceID, index: index, active: !before)
        } catch {
            guard isLive() else { return }
            // A reload may have moved things during the call: find the rule again.
            if let g = groups.firstIndex(where: { $0.id == preferenceID }),
               let r = groups[g].rules.firstIndex(where: { $0.index == index }) {
                setActive(g, r, before)
            }
            show(AuthModel.sentence(for: error))
        }
    }

    private func setActive(_ g: Int, _ r: Int, _ active: Bool) {
        let group = groups[g]
        var rules = group.rules
        let rule = rules[r]
        rules[r] = RuleItem(index: rule.index, text: rule.text, active: active)
        groups[g] = RuleGroup(
            id: group.id, text: group.text, createdAt: group.createdAt,
            fromSignup: group.fromSignup, rules: rules)
    }

    /// A failure keeps what was typed.
    func add() async {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        message = nil
        isWorking = true
        defer { isWorking = false }
        let reply: RuleAdded
        do {
            reply = try await api.addRule(text: text)
        } catch {
            guard isLive() else { return }
            switch error as? APIError {
            case .invalid("empty"): show(Self.empty)
            case .invalid: show(Self.tooLong)
            default: show(AuthModel.sentence(for: error))
            }
            return
        }
        guard isLive() else { return }
        show(["no-rules", "unparsed"].contains(reply.status) ? Self.notRead : Self.added)
        // What was typed while it was working is not lost.
        if draft.trimmingCharacters(in: .whitespacesAndNewlines) == text { draft = "" }
        await reload()
    }

    /// Reloads the list without replacing the message of the add that triggered it.
    private func reload() async {
        guard let fresh = try? await api.rules(), isLive() else { return }
        groups = fresh
        loaded = true
        loadError = nil
    }

    private func show(_ sentence: String) {
        message = sentence
        announce(sentence)
    }
}
