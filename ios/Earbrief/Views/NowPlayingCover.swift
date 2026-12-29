// Now playing as a full-screen cover over the tabs (EAR-B49). Closing it ends nothing.
import SwiftUI

struct NowPlayingCover: View {
    let services: PlayerServices

    var body: some View {
        NavigationStack {
            Group {
                if let model = services.current {
                    PlayerView(model: model).id(ObjectIdentifier(model))
                } else {
                    Theme.background
                }
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(action: close) {
                        // A fixed size, like a system bar button: a text size cap does not reach a toolbar item.
                        Image(systemName: "chevron.down")
                            .font(.system(size: 17, weight: .semibold))
                            .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget)
                    }
                    .accessibilityLabel("Close")
                }
            }
        }
        .tint(Theme.primary)
        .accessibilityAction(.escape, close)
    }

    private func close() { services.isNowPlayingShown = false }
}
