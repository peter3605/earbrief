import SwiftUI

struct PlayerView: View {
    @State var model: PlayerModel
    let services: PlayerServices
    @State private var scrubbing: Double?
    @State private var whySegment: Segment?

    var body: some View {
        List {
            if model.isLoading { ProgressView() }
            if let detail = model.detail {
                Section {
                    Text(detail.title).font(.headline)
                    scrubber
                    controls
                    speeds
                }
                Section("Chapters") {
                    ForEach(Array(model.segments.enumerated()), id: \.offset) { index, segment in
                        chapterRow(index, segment)
                    }
                }
                Section("Offline") { downloadRow(detail) }
            }
            if let message = model.message {
                Section { Text(message).foregroundStyle(.red) }
            }
        }
        .sheet(item: $whySegment) { segment in
            if let why = segment.why { SegmentWhyView(title: segment.title, content: WhyContent(why)) }
        }
        .navigationTitle("Now playing")
        .navigationBarTitleDisplayMode(.inline)
        .task {
            services.activate(model)
            await model.open()
        }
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
            .font(.footnote).foregroundStyle(.secondary).monospacedDigit()
        }
    }

    private var controls: some View {
        HStack(spacing: 24) {
            Spacer()
            Button { model.previousChapter() } label: { Image(systemName: "backward.end.fill") }
                .accessibilityLabel("Previous chapter")
            Button { model.skipBack() } label: { Image(systemName: "gobackward.15") }
                .accessibilityLabel("Back 15 seconds")
            Button { model.togglePlay() } label: {
                Image(systemName: model.isPlaying ? "pause.circle.fill" : "play.circle.fill").font(.largeTitle)
            }
            .accessibilityLabel(model.isPlaying ? "Pause" : "Play")
            Button { model.skipForward() } label: { Image(systemName: "goforward.30") }
                .accessibilityLabel("Forward 30 seconds")
            Button { model.nextChapter() } label: { Image(systemName: "forward.end.fill") }
                .accessibilityLabel("Next chapter")
            Spacer()
        }
        .buttonStyle(.borderless)
        .font(.title2)
    }

    private var speeds: some View {
        Picker("Speed", selection: Binding(get: { model.rate }, set: { model.setRate($0) })) {
            ForEach(PlayerModel.speeds, id: \.self) { Text(Self.speedLabel($0)).tag($0) }
        }
        .pickerStyle(.segmented)
    }

    private func chapterRow(_ index: Int, _ segment: Segment) -> some View {
        HStack {
            Button { model.jump(toChapter: index) } label: {
                HStack {
                    Image(systemName: index == model.currentChapter ? "speaker.wave.2.fill" : "circle")
                        .foregroundStyle(.secondary)
                    Text(segment.title).foregroundStyle(.primary)
                    Spacer()
                    Text(Self.clock(segment.start)).font(.footnote).foregroundStyle(.secondary)
                }
            }
            .buttonStyle(.borderless)
            if model.hasWhy(chapter: index) {
                Button { whySegment = segment } label: { Image(systemName: "info.circle") }
                    .accessibilityLabel("Sources and why: \(segment.title)")
            }
            if model.canRate(chapter: index) {
                let rating = model.rating(ofChapter: index)
                Button { Task { await model.rate(chapter: index, value: 1) } } label: {
                    Image(systemName: rating == 1 ? "hand.thumbsup.fill" : "hand.thumbsup")
                }
                .accessibilityLabel("Thumbs up")
                Button { Task { await model.rate(chapter: index, value: -1) } } label: {
                    Image(systemName: rating == -1 ? "hand.thumbsdown.fill" : "hand.thumbsdown")
                }
                .accessibilityLabel("Thumbs down")
            }
        }
        .buttonStyle(.borderless)
    }

    @ViewBuilder
    private func downloadRow(_ detail: EpisodeDetail) -> some View {
        switch model.downloadState {
        case .none:
            Button("Download") { Task { await model.download() } }
        case .downloading(let fraction):
            ProgressView(value: fraction) { Text("Downloading") }
        case .downloaded:
            Text("Downloaded").foregroundStyle(.secondary)
            Button("Remove download", role: .destructive) { model.removeDownload() }
        case .failed(let sentence):
            Text(sentence).foregroundStyle(.red)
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
