import Foundation
import Observation

@MainActor
@Observable
final class RulesModel {
    private(set) var groups: [RuleGroup] = []
    private(set) var message: String?
    private(set) var isWorking = false
    var draft = ""

    private let api: any EarbriefAPI

    init(api: any EarbriefAPI) { self.api = api }

    func load() async {
        do {
            groups = try await api.rules()
        } catch {
            message = AuthModel.sentence(for: error)
        }
    }

    /// Optimistic: flips the toggle now, and puts it back with the sentence if the server refuses.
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
            // A reload may have moved things during the call: find the rule again.
            if let g = groups.firstIndex(where: { $0.id == preferenceID }),
               let r = groups[g].rules.firstIndex(where: { $0.index == index }) {
                setActive(g, r, before)
            }
            message = AuthModel.sentence(for: error)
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

    func add() async {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        isWorking = true
        defer { isWorking = false }
        do {
            let added = try await api.addRule(text: text)
            switch added.status {
            case "saved":
                message = "Added \(added.ruleCount) rule\(added.ruleCount == 1 ? "" : "s")."
            case "no-rules":
                message = "No rules found in that. Try saying what to skip or prefer."
            case "unparsed":
                message = "Saved. It will be read again later."
            default:
                message = "Saved."
            }
            draft = ""
            await reload()
        } catch APIError.invalid("empty") {
            message = "Type a rule first."
        } catch APIError.invalid {
            message = "That's too long. Shorten it and try again."
        } catch {
            message = AuthModel.sentence(for: error)
        }
    }

    /// Reloads the list without replacing the message of the add that triggered it.
    private func reload() async {
        if let fresh = try? await api.rules() { groups = fresh }
    }
}
