import SwiftUI

struct EpisodesView: View {
    @State var model: EpisodesModel
    let services: PlayerServices

    var body: some View {
        List {
            if let empty = model.emptyMessage {
                Text(empty)
            }
            ForEach(model.episodes, id: \.id) { episode in
                NavigationLink(value: episode) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(episode.title)
                        Text(episode.date).font(.footnote).foregroundStyle(.secondary)
                    }
                }
            }
            if let message = model.message {
                Text(message).foregroundStyle(.red)
            }
        }
        .navigationTitle("Episodes")
        .navigationDestination(for: Episode.self) { episode in
            PlayerView(model: services.makeModel(episodeID: episode.id), services: services)
        }
        .refreshable { await model.load() }
        .task { await model.load() }
    }
}
