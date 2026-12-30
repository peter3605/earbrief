// What is under the bar of Now playing (EAR-B51): the shown story, one rating pair, and at the
// bottom the scrubber divided by story, the transport and the download row. The rules are in
// PlayingScreen and PlayerModel.
import SwiftUI

struct PlayerView: View {
    let model: PlayerModel
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var drag = ScrubDrag()
    @GestureState private var isDragging = false

    var body: some View {
        content
            .foregroundStyle(Theme.onPlayer)
            .sheet(item: Binding(get: { model.sourcesStory }, set: { model.sourcesStory = $0 })) { story in
                if let why = story.why {
                    SegmentWhyView(title: story.title, section: story.section?.key, content: WhyContent(why))
                        .presentationCornerRadius(24)
                }
            }
            .onChange(of: model.message) { _, message in
                if let message { Self.announce(message) }
            }
    }

    @ViewBuilder
    private var content: some View {
        if model.detail != nil {
            let listed = PlayingScreen.listed(model.segments)
            let shown = PlayingScreen.shown(current: model.currentChapter, listed: listed)
            VStack(spacing: 0) {
                middle(shown)
                // Full height first: the middle scrolls in what is left.
                if model.isLoading {
                    // A failed stream is being fetched again.
                    spinner.padding(.vertical, 8).layoutPriority(1)
                } else if let message = model.message {
                    messageLine(message).layoutPriority(1)
                }
                bottom(listed: listed, shown: shown)
                    .fixedSize(horizontal: false, vertical: true)
                    .layoutPriority(1)
            }
            .padding(.horizontal, Theme.pageMargin)
        } else if model.isLoading || model.message == nil {
            spinner
        } else if let message = model.message {
            failedToLoad(message)
        }
    }

    private var spinner: some View {
        ProgressView().tint(Theme.onPlayer).accessibilityLabel("Loading")
    }

    private func failedToLoad(_ message: String) -> some View {
        ScrollView {
            VStack(spacing: 20) {
                Text(message).themeFont(.body).multilineTextAlignment(.center)
                Button {
                    Task { await model.open() }
                } label: {
                    Text("Try again")
                        .themeFont(.button)
                        .padding(.horizontal, 28)
                        .frame(minHeight: 52)
                        .foregroundStyle(Theme.onSignal)
                        .background(Theme.signal, in: RoundedRectangle(cornerRadius: 12))
                }
                .buttonStyle(.plain)
            }
            .frame(maxWidth: .infinity)
            .padding(Theme.pageMargin)
            .containerRelativeFrame(.vertical, alignment: .center)
        }
        .scrollBounceBehavior(.basedOnSize)
    }

    // MARK: the story

    /// Centred in the space left, with the rating pair at its foot; scrolls when it does not fit.
    private func middle(_ shown: Int?) -> some View {
        GeometryReader { space in
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    Spacer(minLength: 8)
                    story(shown)
                    Spacer(minLength: 16)
                    if let shown { ratingPair(shown) }
                }
                .padding(.bottom, 20)
                .frame(maxWidth: .infinity, minHeight: space.size.height, alignment: .leading)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
    }

    private func story(_ shown: Int?) -> some View {
        let segment = shown.map { model.segments[$0] }
        return VStack(alignment: .leading, spacing: 18) {
            if let section = segment?.section {
                Text(section.label)
                    .themeFont(.chip)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 5)
                    .foregroundStyle(Theme.color(.onSection))
                    .background(Theme.section(section.key), in: RoundedRectangle(cornerRadius: 6))
            }
            HeadingText(text: segment?.title ?? model.detail?.title ?? "", role: .playerTitle)
                // Larger than this, words break in the middle on a small phone.
                .dynamicTypeSize(...DynamicTypeSize.accessibility3)
            if let segment, segment.why != nil {
                Button {
                    model.sourcesStory = segment
                } label: {
                    Text("Sources and why you got this")
                        .underline()
                        .themeFont(.link)
                        .multilineTextAlignment(.leading)
                        .frame(minHeight: Theme.minTarget)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
    }

    private func ratingPair(_ shown: Int) -> some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(spacing: 10))
            : AnyLayout(HStackLayout(spacing: 10))
        return layout {
            rateButton("More like this", value: 1, chapter: shown)
            rateButton("Less like this", value: -1, chapter: shown)
        }
        .disabled(!model.canRate(chapter: shown))
    }

    private func rateButton(_ label: String, value: Int, chapter: Int) -> some View {
        let chosen = model.rating(ofChapter: chapter) == value
        // Disabled is an outline with muted words: plainly off, and still readable on ink.
        let enabled = model.canRate(chapter: chapter)
        let shape = RoundedRectangle(cornerRadius: 12)
        return Button {
            Task {
                await PlayingScreen.rate(model, chapter: chapter, value: value, announce: Self.announce)
            }
        } label: {
            Text(label)
                .themeFont(.button)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 8)
                .frame(maxWidth: .infinity, minHeight: 52)
                .foregroundStyle(
                    !enabled ? Theme.color(.playerMuted) : chosen ? Theme.onSignal : Theme.onPlayer)
                .background(
                    !enabled ? Color.clear : chosen ? Theme.signal : Theme.color(.playerButton), in: shape)
                .overlay { if !enabled { shape.strokeBorder(Theme.color(.playerIdle), lineWidth: 1.5) } }
        }
        .buttonStyle(UndimmedButtonStyle())
        .accessibilityAddTraits(chosen ? .isSelected : [])
    }

    private func messageLine(_ message: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Image(systemName: "exclamationmark.triangle.fill").accessibilityHidden(true)
            Text(message).fixedSize(horizontal: false, vertical: true)
        }
        .themeFont(.time)
        .dynamicTypeSize(...DynamicTypeSize.accessibility2)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.vertical, 8)
    }

    // MARK: the bottom, on screen at every text size

    private func bottom(listed: [Int], shown: Int?) -> some View {
        VStack(spacing: 0) {
            scrubber(listed: listed, shown: shown)
            HStack {
                Text(Self.clock(drag.position ?? model.position))
                Spacer()
                Text(Self.clock(model.duration))
            }
            .themeFont(.time)
            .foregroundStyle(Theme.color(.playerMuted))
            transport(listed: listed)
                .padding(.top, 14)
                .padding(.horizontal, 4)
            downloadRow.padding(.top, 8)
        }
        .dynamicTypeSize(...DynamicTypeSize.accessibility2)
        .padding(.bottom, 8)
    }

    private func scrubber(listed: [Int], shown: Int?) -> some View {
        GeometryReader { space in
            let layout = ScrubberLayout(
                segments: model.segments, listed: listed, duration: model.duration,
                width: space.size.width)
            HStack(spacing: ScrubberLayout.gap) {
                if listed.isEmpty {
                    bar(Theme.color(.playerIdle))
                        .frame(width: layout.widths[0])
                        .accessibilityElement()
                        .accessibilityLabel("Position")
                        .accessibilityValue(CountWords.spokenLength(model.position))
                        .accessibilityAdjustableAction { direction in
                            let step = direction == .increment ? PlayerModel.backSeconds : -PlayerModel.backSeconds
                            model.seek(to: model.position + step)
                        }
                } else {
                    ForEach(Array(listed.enumerated()), id: \.offset) { block, chapter in
                        Button {
                            PlayingScreen.play(model, chapter: chapter)
                        } label: {
                            bar(
                                chapter == shown
                                    ? Theme.section(model.segments[chapter].section?.key)
                                    : Theme.color(.playerIdle)
                            )
                        }
                        .buttonStyle(.plain)
                        .frame(width: layout.widths[block])
                        .accessibilityLabel("Skip to: \(model.segments[chapter].title)")
                        .accessibilityAddTraits(chapter == shown ? .isSelected : [])
                    }
                }
            }
            .contentShape(Rectangle())
            // Past a few points it is a drag, which takes over from the block's tap.
            .highPriorityGesture(
                DragGesture(minimumDistance: 8, coordinateSpace: .local)
                    .updating($isDragging) { _, state, _ in state = true }
                    .onChanged { drag.move(toX: $0.location.x, in: layout) }
                    .onEnded { drag.release(atX: $0.location.x, in: layout) { model.seek(to: $0) } }
            )
        }
        .frame(height: Theme.minTarget)
        // A drag the system cancels never ends: let go of it.
        .onChange(of: isDragging) { _, dragging in
            if !dragging { drag.cancel() }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Skip to a story")
    }

    private func bar(_ color: Color) -> some View {
        RoundedRectangle(cornerRadius: 4)
            .fill(color)
            .frame(height: 18)
            .frame(maxWidth: .infinity, minHeight: Theme.minTarget)
            .contentShape(Rectangle())
    }

    private func transport(listed: [Int]) -> some View {
        HStack(spacing: 0) {
            control("Previous story", symbol: "backward.end.fill", action: { model.previousChapter() }) {
                Image(systemName: "backward.end.fill").font(.system(size: 24))
            }
            Spacer(minLength: 4)
            control("Back 15 seconds", symbol: "gobackward.15", action: { model.skipBack() }) {
                Text("\u{2212}15").font(Font(Theme.uiFont(size: 18, weight: 700)))
            }
            Spacer(minLength: 4)
            playButton
            Spacer(minLength: 4)
            control("Forward 30 seconds", symbol: "goforward.30", action: { model.skipForward() }) {
                Text("+30").font(Font(Theme.uiFont(size: 18, weight: 700)))
            }
            Spacer(minLength: 4)
            control("Next story", symbol: "forward.end.fill", action: { model.nextChapter() }) {
                Image(systemName: "forward.end.fill").font(.system(size: 24))
            }
            .disabled(!PlayingScreen.hasNext(current: model.currentChapter, listed: listed))
            .opacity(PlayingScreen.hasNext(current: model.currentChapter, listed: listed) ? 1 : 0.4)
        }
    }

    // The symbols keep their size so five stay on one line; the large content viewer shows them big.
    private func control(
        _ label: String, symbol: String, action: @escaping () -> Void,
        @ViewBuilder face: () -> some View
    ) -> some View {
        Button(action: action) {
            face()
                .frame(minWidth: 52, minHeight: 52)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
        .accessibilityShowsLargeContentViewer { Label(label, systemImage: symbol) }
    }

    private var playButton: some View {
        let label = model.isPlaying ? "Pause" : "Play"
        let symbol = model.isPlaying ? "pause.fill" : "play.fill"
        return Button {
            model.togglePlay()
        } label: {
            Image(systemName: symbol)
                .font(.system(size: 32))
                .foregroundStyle(Theme.onSignal)
                .frame(width: 84, height: 84)
                .background(Theme.signal, in: Circle())
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(label)
        .accessibilityShowsLargeContentViewer { Label(label, systemImage: symbol) }
    }

    @ViewBuilder
    private var downloadRow: some View {
        switch model.downloadState {
        case .none:
            Button {
                Task { await model.download() }
            } label: {
                rowLabel("Save to this phone", symbol: "arrow.down.circle")
            }
            .buttonStyle(.plain)
        case .downloading(let fraction):
            HStack(spacing: 8) {
                ProgressView().tint(Theme.onPlayer).accessibilityHidden(true)
                Text(PlayingScreen.savingLine(fraction)).themeFont(.time)
            }
            .frame(maxWidth: .infinity, minHeight: Theme.minTarget)
        case .downloaded:
            Menu {
                Button("Remove from this phone", systemImage: "trash", role: .destructive) {
                    model.removeDownload()
                }
            } label: {
                rowLabel("Saved on this phone", symbol: "checkmark.circle.fill")
            }
        case .failed(let sentence):
            HStack(spacing: 10) {
                Text(sentence).themeFont(.time).fixedSize(horizontal: false, vertical: true)
                Button {
                    Task { await model.download() }
                } label: {
                    Text("Try again")
                        .underline()
                        .themeFont(.link)
                        .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
            .frame(maxWidth: .infinity, minHeight: Theme.minTarget)
        }
    }

    private func rowLabel(_ text: String, symbol: String) -> some View {
        HStack(spacing: 8) {
            Image(systemName: symbol).accessibilityHidden(true)
            Text(text)
        }
        .themeFont(.time)
        .foregroundStyle(Theme.onPlayer)
        .frame(maxWidth: .infinity, minHeight: Theme.minTarget)
        .contentShape(Rectangle())
    }

    static func announce(_ sentence: String) {
        UIAccessibility.post(notification: .announcement, argument: sentence)
    }

    static func clock(_ seconds: Double) -> String {
        let total = max(0, Int(seconds))
        let hours = total / 3600, minutes = total % 3600 / 60, secs = total % 60
        return hours > 0
            ? String(format: "%d:%02d:%02d", hours, minutes, secs)
            : String(format: "%d:%02d", minutes, secs)
    }

    private static func speedNumber(_ speed: Double) -> String {
        speed == speed.rounded() ? "\(Int(speed))" : "\(speed)"
    }

    static func speedLabel(_ speed: Double) -> String { "\(speedNumber(speed))×" }

    static func spokenSpeed(_ speed: Double) -> String { "Playback speed, \(speedNumber(speed)) times" }
}

/// The plain style fades a disabled label until it cannot be read; this one leaves the colours be.
private struct UndimmedButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.opacity(configuration.isPressed ? 0.7 : 1)
    }
}
