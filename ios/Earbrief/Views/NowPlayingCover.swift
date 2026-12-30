// Now playing as a full-screen cover over the tabs (EAR-B49, EAR-B51): ink in light and dark, with
// close, the day and the speed in a row of our own on the page margins. The row is the bar's title:
// bar items sit further in, and it is the dark bar that keeps the status bar white. Closing it ends
// nothing.
import SwiftUI

struct NowPlayingCover: View {
    let services: PlayerServices
    let timeZone: String?

    var body: some View {
        GeometryReader { space in
            screen(width: space.size.width)
        }
        .tint(Theme.onPlayer)
        .accessibilityAction(.escape, close)
    }

    private func screen(width: CGFloat) -> some View {
        NavigationStack {
            Group {
                if let model = services.current {
                    PlayerView(model: model).id(ObjectIdentifier(model))
                } else {
                    Color.clear
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Theme.playerBackground.ignoresSafeArea())
            .navigationBarTitleDisplayMode(.inline)
            // A dark bar is also what keeps the status bar legible over the ink.
            .toolbarBackground(Theme.playerBackground, for: .navigationBar)
            .toolbarBackground(.visible, for: .navigationBar)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                plainItem(.principal) {
                    topRow.frame(width: max(0, width - 2 * Theme.pageMargin), height: Theme.minTarget)
                }
            }
        }
    }

    private var topRow: some View {
        ZStack {
            // Clear of the two buttons, and centred whatever their widths.
            dayHeading.padding(.horizontal, 56)
            HStack {
                closeButton
                Spacer(minLength: 0)
                speedMenu
            }
        }
        .frame(maxWidth: .infinity)
    }

    /// An item without the glass capsule iOS 26 puts behind it.
    @ToolbarContentBuilder
    private func plainItem(
        _ placement: ToolbarItemPlacement, @ViewBuilder content: () -> some View
    ) -> some ToolbarContent {
        if #available(iOS 26.0, *) {
            ToolbarItem(placement: placement, content: content).sharedBackgroundVisibility(.hidden)
        } else {
            ToolbarItem(placement: placement, content: content)
        }
    }

    // Fixed sizes, like system bar items, with the large content viewer: a text size cap does not
    // reach a toolbar item.
    private var closeButton: some View {
        Button(action: close) {
            Image(systemName: "chevron.down")
                .font(.system(size: 19, weight: .bold))
                .foregroundStyle(Theme.onPlayer)
                .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget, alignment: .leading)
                .contentShape(Rectangle())
        }
        // Plain, or the bar draws its own shorter button.
        .buttonStyle(.plain)
        .accessibilityLabel("Close")
        .accessibilityShowsLargeContentViewer { Label("Close", systemImage: "chevron.down") }
    }

    @ViewBuilder
    private var dayHeading: some View {
        if let date = services.current?.detail?.date {
            let today = DayWords.today(services.now(), timeZone: timeZone ?? TimeZone.current.identifier)
            Text(DayWords.heading(date, today: today))
                .font(Font(Theme.uiFont(size: 16, weight: 600)))
                .foregroundStyle(Theme.onPlayer)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
        }
    }

    @ViewBuilder
    private var speedMenu: some View {
        if let model = services.current, model.detail != nil {
            Menu {
                Picker("Speed", selection: Binding(get: { model.rate }, set: { model.setRate($0) })) {
                    ForEach(PlayerModel.speeds, id: \.self) { Text(PlayerView.speedLabel($0)).tag($0) }
                }
            } label: {
                Text(PlayerView.speedLabel(model.rate))
                    .font(Font(Theme.uiFont(size: 17, weight: 700, tabular: true)))
                    .foregroundStyle(Theme.onPlayer)
                    .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget, alignment: .trailing)
                    .contentShape(Rectangle())
            }
            .menuStyle(.button)
            .buttonStyle(.plain)
            .accessibilityLabel(PlayerView.spokenSpeed(model.rate))
            .accessibilityShowsLargeContentViewer { Text(PlayerView.speedLabel(model.rate)) }
        }
    }

    private func close() {
        services.current?.sourcesStory = nil
        services.isNowPlayingShown = false
    }
}
