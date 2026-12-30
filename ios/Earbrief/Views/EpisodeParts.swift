// What Today and Earlier are drawn from (EAR-B50): the layout of the story blocks, the strip of
// section colours, the headings and the card offering an episode that is on the phone.
import SwiftUI

/// A subview with a weight shares the height the others leave over.
private struct BlockWeight: LayoutValueKey {
    static let defaultValue: Double? = nil
}

extension View {
    func blockWeight(_ weight: Double) -> some View { layoutValue(key: BlockWeight.self, value: weight) }
}

/// A column that fills `height`: the weighted subviews share it by weight, none smaller than its
/// content or a tap target. When they do not fit the column is taller, and scrolls.
struct BlockColumn: Layout {
    let height: CGFloat

    private func heights(width: CGFloat?, _ subviews: Subviews) -> [CGFloat] {
        let ideal = subviews.map { $0.sizeThatFits(ProposedViewSize(width: width, height: nil)).height }
        let flexible = subviews.indices.filter { subviews[$0][BlockWeight.self] != nil }
        let fixed = subviews.indices.filter { subviews[$0][BlockWeight.self] == nil }
            .reduce(CGFloat(0)) { $0 + ideal[$1] }
        let gaps = Theme.blockGap * CGFloat(max(flexible.count - 1, 0))
        let shared = StoryBlock.heights(
            weights: flexible.map { subviews[$0][BlockWeight.self] ?? 0 },
            minimums: flexible.map { Double(max(ideal[$0], Theme.minTarget)) },
            total: Double(height - fixed - gaps))
        var result = ideal
        for (index, value) in zip(flexible, shared) { result[index] = CGFloat(value) }
        return result
    }

    private func gap(before index: Int, _ subviews: Subviews) -> CGFloat {
        guard index > 0, subviews[index][BlockWeight.self] != nil,
            subviews[index - 1][BlockWeight.self] != nil
        else { return 0 }
        return Theme.blockGap
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let all = heights(width: proposal.width, subviews)
        let total = subviews.indices.reduce(CGFloat(0)) { $0 + all[$1] + gap(before: $1, subviews) }
        return CGSize(width: proposal.width ?? 0, height: max(total, height))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let all = heights(width: bounds.width, subviews)
        var y = bounds.minY
        for index in subviews.indices {
            y += gap(before: index, subviews)
            // A trailing row with no weight sits at the bottom.
            if index == subviews.count - 1, index > 0, subviews[index][BlockWeight.self] == nil {
                y = max(y, bounds.maxY - all[index])
            }
            subviews[index].place(
                at: CGPoint(x: bounds.minX, y: y),
                proposal: ProposedViewSize(width: bounds.width, height: all[index]))
            y += all[index]
        }
    }
}

/// A screen of one colour whose content is told how tall the space is, scrolls when taller and
/// reloads when pulled.
struct FillingScreen<Content: View>: View {
    let color: Color
    let reload: () async -> Void
    @ViewBuilder let content: (CGFloat) -> Content

    var body: some View {
        GeometryReader { space in
            ScrollView {
                content(space.size.height).frame(maxWidth: .infinity)
            }
            .refreshable { await reload() }
            .clipped()
        }
        .background(color.ignoresSafeArea())
    }
}

/// The screen's title, drawn: there is no title bar above it.
struct ScreenHeading: View {
    let text: String

    var body: some View {
        HeadingText(text: text)
            // Larger than this, a weekday no longer fits one line of a small phone.
            .dynamicTypeSize(...DynamicTypeSize.accessibility2)
    }
}

/// Each story's share of the episode in its section's colour. Says nothing to VoiceOver.
struct SectionStrip: View {
    let blocks: [StoryBlock]
    let height: CGFloat

    var body: some View {
        GeometryReader { space in
            let gaps = Theme.blockGap * CGFloat(max(blocks.count - 1, 0))
            let total = blocks.reduce(0) { $0 + max($1.seconds, 0) }
            HStack(spacing: Theme.blockGap) {
                ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                    let share = total > 0 ? max(block.seconds, 0) / total : 1 / Double(blocks.count)
                    Theme.section(block.section?.key)
                        .frame(width: max(0, (space.size.width - gaps) * CGFloat(share)))
                }
            }
        }
        .frame(height: height)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .accessibilityHidden(true)
    }
}

/// The newest episode on this phone, offered when today's cannot be had.
struct SavedEpisodeCard: View {
    let episode: Episode
    let blocks: [StoryBlock]
    let today: String
    let play: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 6) {
                Text(DayWords.heading(episode.date, today: today))
                    .themeFont(.title)
                    .dynamicTypeSize(...DynamicTypeSize.accessibility2)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                Text(CountWords.savedLine(seconds: episode.durationSeconds))
                    .themeFont(.body)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !blocks.isEmpty { SectionStrip(blocks: blocks, height: 72) }
            Button(action: play) {
                HStack(spacing: 10) {
                    Image(systemName: "play.fill").accessibilityHidden(true)
                    Text(DayWords.shortPlayLabel(episode.date, today: today))
                        .fixedSize(horizontal: false, vertical: true)
                }
                .themeFont(.button)
                .frame(maxWidth: .infinity, minHeight: Theme.buttonHeight)
                .padding(.horizontal, 12)
                .foregroundStyle(Theme.onPlayer)
                .background(Theme.playerBackground, in: RoundedRectangle(cornerRadius: 12))
            }
            .buttonStyle(.plain)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 20)
        .padding(.top, 22)
        .padding(.bottom, 20)
        .foregroundStyle(Theme.onSignal)
        .background(Theme.signal, in: RoundedRectangle(cornerRadius: 20))
    }
}
