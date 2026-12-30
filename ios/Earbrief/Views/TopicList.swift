import SwiftUI

/// The tick list sign-up shows.
struct TopicList: View {
    let model: TopicsModel

    var body: some View {
        ForEach(model.topics, id: \.key) { topic in
            Button {
                model.toggle(topic.key)
            } label: {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(topic.name).foregroundStyle(Theme.text)
                        Text(topic.description).themeFont(.footnote).foregroundStyle(Theme.muted)
                        if let region = topic.regionName {
                            Text(region).themeFont(.footnote).foregroundStyle(Theme.muted)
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
