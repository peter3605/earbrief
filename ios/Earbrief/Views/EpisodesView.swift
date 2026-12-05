import SwiftUI

struct EpisodesView: View {
    @State var model: EpisodesModel

    var body: some View {
        List {
            if let empty = model.emptyMessage {
                Text(empty)
            }
            ForEach(model.episodes, id: \.id) { episode in
                VStack(alignment: .leading, spacing: 4) {
                    Text(episode.title)
                    Text(episode.date).font(.footnote).foregroundStyle(.secondary)
                }
            }
            if let message = model.message {
                Text(message).foregroundStyle(.red)
            }
        }
        .navigationTitle("Episodes")
        .refreshable { await model.load() }
        .task { await model.load() }
    }
}
