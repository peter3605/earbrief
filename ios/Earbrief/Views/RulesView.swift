import SwiftUI

struct RulesView: View {
    @State var model: RulesModel

    var body: some View {
        List {
            Section("Add a rule") {
                TextField("Say what to skip or prefer", text: $model.draft, axis: .vertical)
                Button("Add") { Task { await model.add() } }
                    .disabled(model.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                        || model.isWorking)
                if let message = model.message { Text(message).themeFont(.footnote) }
            }
            .themedRows()
            ForEach(model.groups, id: \.id) { group in
                Section(group.text) {
                    ForEach(group.rules, id: \.index) { rule in
                        Toggle(rule.text, isOn: Binding(
                            get: { rule.active },
                            set: { _ in Task { await model.toggle(preferenceID: group.id, index: rule.index) } }))
                    }
                }
                .themedRows()
            }
        }
        .themedScreen()
        .navigationTitle("In your own words")
        .refreshable { await model.load() }
        .task { await model.load() }
    }
}
