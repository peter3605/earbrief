// The three tabs and our own bar for them (EAR-B49, decision 0038). The system's bar is hidden,
// so this one carries what it gave: the tab bar and selected traits and the large content viewer.
import SwiftUI

enum AppTab: CaseIterable {
    case today, earlier, mix

    var title: String {
        switch self {
        case .today: "Today"
        case .earlier: "Earlier"
        case .mix: "Your mix"
        }
    }

    func traits(selected: AppTab) -> AccessibilityTraits {
        self == selected ? [.isButton, .isSelected] : .isButton
    }
}

/// The chosen tab. An object so that a test can change it on a hosted `HomeView`.
@MainActor
@Observable
final class AppTabs {
    var selected: AppTab

    init(_ selected: AppTab = .today) { self.selected = selected }
}

struct AppTabBar: View {
    @Binding var selection: AppTab

    var body: some View {
        HStack(spacing: 0) {
            ForEach(AppTab.allCases, id: \.self) { tab in
                Button { selection = tab } label: {
                    VStack(spacing: 4) {
                        TabIcon(tab: tab).frame(height: 22)
                        Text(tab.title).themeFont(.label).lineLimit(1)
                    }
                    .frame(maxWidth: .infinity, minHeight: 48)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .foregroundStyle(tab == selection ? Theme.text : Theme.faint)
                .accessibilityLabel(tab.title)
                .accessibilityAddTraits(tab.traits(selected: selection))
                .accessibilityShowsLargeContentViewer {
                    TabIcon(tab: tab)
                    Text(tab.title)
                }
            }
        }
        // Past this size "Your mix" no longer fits a third of the SE; the viewer covers larger ones.
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
        .padding(.horizontal, 12)
        .padding(.top, 8)
        .padding(.bottom, 4)
        .background(Theme.surface.ignoresSafeArea(edges: .bottom))
        .accessibilityElement(children: .contain)
        .accessibilityAddTraits(.isTabBar)
    }
}

private struct TabIcon: View {
    let tab: AppTab

    var body: some View {
        switch tab {
        case .today:
            // Three stacked blocks: the running order.
            VStack(spacing: 2) {
                ForEach(0..<3, id: \.self) { _ in Rectangle().frame(width: 20, height: 5) }
            }
        case .earlier:
            Image(systemName: "clock.arrow.circlepath").font(.system(size: 20, weight: .semibold))
        case .mix:
            Image(systemName: "slider.horizontal.3").font(.system(size: 20, weight: .semibold))
        }
    }
}
