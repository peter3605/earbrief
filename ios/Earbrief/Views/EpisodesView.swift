// The Earlier tab: the episode list, until EAR-B50 draws it.
import SwiftUI

struct EpisodesView: View {
    @State var model: EpisodesModel
    let services: PlayerServices

    var body: some View {
        List {
            if let empty = model.emptyMessage {
                Text(empty).themedRows()
            }
            ForEach(model.episodes, id: \.id) { episode in
                Button { services.open(episodeID: episode.id) } label: {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(episode.title).themeFont(.story)
                        Text(episode.date).themeFont(.footnote).foregroundStyle(Theme.muted)
                    }
                    .frame(maxWidth: .infinity, minHeight: Theme.minTarget, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .themedRows()
            }
            if let message = model.message {
                Text(message).foregroundStyle(Theme.danger).themedRows()
            }
        }
        .themedScreen()
        .navigationTitle("Earlier")
        .refreshable { await model.load() }
        .task { await model.load() }
    }
}
