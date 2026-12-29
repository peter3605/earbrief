import SwiftUI

struct PlayerView: View {
    let model: PlayerModel
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var scrubbing: Double?
    @State private var whySegment: Segment?

    var body: some View {
        List {
            if model.isLoading { ProgressView().themedRows() }
            if let detail = model.detail {
                Section {
                    Text(detail.title).themeFont(.heading)
                    scrubber
                    controls
                    speeds
                }
                .themedRows()
                Section("Chapters") {
                    ForEach(Array(model.segments.enumerated()), id: \.offset) { index, segment in
                        chapterRow(index, segment)
                    }
                }
                .themedRows()
                Section("Offline") { downloadRow(detail) }
                    .themedRows()
            }
            if let message = model.message {
                Section { Text(message).foregroundStyle(Theme.danger) }
                    .themedRows()
            }
        }
        .themedScreen()
        .sheet(item: $whySegment) { segment in
            if let why = segment.why { SegmentWhyView(title: segment.title, content: WhyContent(why)) }
        }
        .navigationTitle("Now playing")
        .navigationBarTitleDisplayMode(.inline)
    }

    private var scrubber: some View {
        VStack {
            Slider(
                value: Binding(get: { scrubbing ?? model.position }, set: { scrubbing = $0 }),
                in: 0...max(model.duration, 1)
            ) { editing in
                if !editing, let target = scrubbing {
                    model.seek(to: target)
                    scrubbing = nil
                }
            }
            HStack {
                Text(Self.clock(scrubbing ?? model.position))
                Spacer()
                Text(Self.clock(model.duration))
            }
            .themeFont(.time).foregroundStyle(Theme.muted)
        }
    }

    private var controls: some View {
        HStack(spacing: 12) {
            Spacer(minLength: 0)
            transport("backward.end.fill", "Previous chapter") { model.previousChapter() }
            transport("gobackward.15", "Back 15 seconds") { model.skipBack() }
            transport(
                model.isPlaying ? "pause.circle.fill" : "play.circle.fill",
                model.isPlaying ? "Pause" : "Play", font: .largeTitle
            ) { model.togglePlay() }
            transport("goforward.30", "Forward 30 seconds") { model.skipForward() }
            transport("forward.end.fill", "Next chapter") { model.nextChapter() }
            Spacer(minLength: 0)
        }
        .buttonStyle(.borderless)
        // Five buttons stay on one line on the SE; the large content viewer covers larger sizes.
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
    }

    private func transport(
        _ symbol: String, _ label: String, font: Font = .title2, action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(font)
                .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget)
                .contentShape(Rectangle())
        }
        .accessibilityLabel(label)
        .accessibilityShowsLargeContentViewer { Label(label, systemImage: symbol) }
    }

    private var speeds: some View {
        Picker("Speed", selection: Binding(get: { model.rate }, set: { model.setRate($0) })) {
            ForEach(PlayerModel.speeds, id: \.self) { Text(Self.speedLabel($0)).tag($0) }
        }
        .pickerStyle(.segmented)
    }

    /// At accessibility sizes the title takes its own line and the buttons sit under it.
    private func chapterRow(_ index: Int, _ segment: Segment) -> some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 8))
            : AnyLayout(HStackLayout(spacing: 4))
        return layout {
            Button { model.jump(toChapter: index) } label: {
                HStack {
                    Image(systemName: index == model.currentChapter ? "speaker.wave.2.fill" : "circle")
                        .foregroundStyle(Theme.muted)
                    // The time goes under the title when the text is large, or words would break.
                    if typeSize.isAccessibilitySize {
                        VStack(alignment: .leading, spacing: 4) {
                            chapterTitle(segment)
                            chapterTime(segment)
                        }
                        Spacer(minLength: 0)
                    } else {
                        chapterTitle(segment)
                        Spacer(minLength: 4)
                        chapterTime(segment)
                    }
                }
                .frame(minHeight: Theme.minTarget)
                .contentShape(Rectangle())
            }
            .buttonStyle(.borderless)
            HStack(spacing: 4) {
                if model.hasWhy(chapter: index) {
                    icon("info.circle", "Sources and why: \(segment.title)") { whySegment = segment }
                }
                if model.canRate(chapter: index) {
                    let rating = model.rating(ofChapter: index)
                    icon(rating == 1 ? "hand.thumbsup.fill" : "hand.thumbsup", "Thumbs up") {
                        Task { await model.rate(chapter: index, value: 1) }
                    }
                    icon(rating == -1 ? "hand.thumbsdown.fill" : "hand.thumbsdown", "Thumbs down") {
                        Task { await model.rate(chapter: index, value: -1) }
                    }
                }
            }
        }
        .buttonStyle(.borderless)
    }

    private func chapterTitle(_ segment: Segment) -> some View {
        Text(segment.title).foregroundStyle(Theme.text).multilineTextAlignment(.leading)
    }

    private func chapterTime(_ segment: Segment) -> some View {
        Text(Self.clock(segment.start)).themeFont(.time).foregroundStyle(Theme.muted)
    }

    private func icon(_ symbol: String, _ label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget)
                .contentShape(Rectangle())
        }
        .accessibilityLabel(label)
    }

    @ViewBuilder
    private func downloadRow(_ detail: EpisodeDetail) -> some View {
        switch model.downloadState {
        case .none:
            Button("Download") { Task { await model.download() } }
        case .downloading(let fraction):
            ProgressView(value: fraction) { Text("Downloading") }
        case .downloaded:
            Text("Downloaded").foregroundStyle(Theme.muted)
            Button("Remove download", role: .destructive) { model.removeDownload() }
        case .failed(let sentence):
            Text(sentence).foregroundStyle(Theme.danger)
            Button("Try again") { Task { await model.download() } }
        }
    }

    static func clock(_ seconds: Double) -> String {
        let total = max(0, Int(seconds))
        let hours = total / 3600, minutes = total % 3600 / 60, secs = total % 60
        return hours > 0
            ? String(format: "%d:%02d:%02d", hours, minutes, secs)
            : String(format: "%d:%02d", minutes, secs)
    }

    static func speedLabel(_ speed: Double) -> String {
        speed == speed.rounded() ? "\(Int(speed))x" : "\(speed)x"
    }
}
