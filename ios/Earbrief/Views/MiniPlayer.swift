// The strip above the tab bar while an episode is loaded and Now playing is not shown (EAR-B49).
import SwiftUI

/// What the mini player shows, or nil when there is none. Pure, so a test can check the rule.
struct MiniPlayerState: Equatable {
    let title: String
    let sectionKey: String?
    let isPlaying: Bool

    static func make(
        detail: EpisodeDetail?, chapter: Int, isPlaying: Bool, nowPlayingShown: Bool
    ) -> MiniPlayerState? {
        guard let detail, !nowPlayingShown else { return nil }
        let segment = detail.segments.indices.contains(chapter) ? detail.segments[chapter] : nil
        return MiniPlayerState(
            title: segment?.title ?? detail.title, sectionKey: segment?.section?.key, isPlaying: isPlaying)
    }

    var accessibilityLabel: String { "Now playing: \(title)" }
    var buttonLabel: String { isPlaying ? "Pause" : "Play" }
}

struct MiniPlayer: View {
    let state: MiniPlayerState
    let open: () -> Void
    let toggle: () -> Void

    var body: some View {
        HStack(spacing: 8) {
            Button(action: open) {
                HStack(spacing: 12) {
                    RoundedRectangle(cornerRadius: 2)
                        .fill(Theme.section(state.sectionKey))
                        .frame(width: 8, height: 32)
                    Text(state.title).themeFont(.bodyStrong).lineLimit(1)
                    Spacer(minLength: 0)
                }
                .frame(maxWidth: .infinity, minHeight: 60)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(state.accessibilityLabel)
            Button(action: toggle) {
                Image(systemName: state.isPlaying ? "pause.fill" : "play.fill")
                    .font(.system(size: 17, weight: .bold))
                    .foregroundStyle(Theme.onSignal)
                    .frame(width: 40, height: 40)
                    .background(Theme.signal, in: Circle())
                    .frame(width: Theme.minTarget, height: Theme.minTarget)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(state.buttonLabel)
        }
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
        .foregroundStyle(Theme.onPlayer)
        .padding(.leading, 16)
        .padding(.trailing, 8)
        .background(Theme.playerBackground, in: RoundedRectangle(cornerRadius: Theme.miniCornerRadius))
        .padding(.horizontal, 12)
        .padding(.bottom, 10)
        .padding(.top, 8)
    }
}
