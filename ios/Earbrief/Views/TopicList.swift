import SwiftUI

/// The tick list used by onboarding and the Topics tab.
struct TopicList: View {
    let model: TopicsModel

    var body: some View {
        ForEach(model.topics, id: \.key) { topic in
            Button {
                model.toggle(topic.key)
            } label: {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(topic.name).foregroundStyle(.primary)
                        Text(topic.description).font(.footnote).foregroundStyle(.secondary)
                        if let region = topic.regionName {
                            Text(region).font(.footnote).foregroundStyle(.secondary)
                        }
                    }
                    Spacer()
                    Image(systemName: model.chosen.contains(topic.key) ? "checkmark.circle.fill" : "circle")
                }
            }
            .accessibilityAddTraits(model.chosen.contains(topic.key) ? .isSelected : [])
        }
    }
}

struct TopicsView: View {
    @State var model: TopicsModel

    var body: some View {
        Form {
            Section { TopicList(model: model) }
            if let message = model.message {
                Section { Text(message) }
            }
            Section {
                Button("Save") { Task { await model.save(successMessage: "Saved.") } }
                    .disabled(!model.canSave)
            }
        }
        .navigationTitle("Topics")
        .task { await model.load() }
    }
}
