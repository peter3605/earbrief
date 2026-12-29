// The Today tab until EAR-B50 draws it: the newest episode and a Play button.
import SwiftUI

struct TodayView: View {
    @State var model: EpisodesModel
    let services: PlayerServices

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if let newest = model.episodes.first {
                    Text(newest.title).themeFont(.display).accessibilityAddTraits(.isHeader)
                    Button("Play") { services.open(episodeID: newest.id) }
                        .buttonStyle(PrimaryButtonStyle())
                } else if let empty = model.emptyMessage {
                    Text(empty)
                } else if model.message == nil {
                    ProgressView()
                }
                if let message = model.message {
                    Text(message).foregroundStyle(Theme.danger)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(Theme.pageMargin)
        }
        .themedScreen()
        .navigationTitle("Today")
        .navigationBarTitleDisplayMode(.inline)
        .refreshable { await model.load() }
        .task { await model.load() }
    }
}
