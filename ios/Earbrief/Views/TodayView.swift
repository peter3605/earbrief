// The Today tab (EAR-B50, docs/specs/ios-app.md): the newest episode as blocks, or the screen for
// a first episode being made, a day that was missed, or no network. TodayState picks which.
import SwiftUI

struct TodayView: View {
    let model: EpisodesModel
    let services: PlayerServices
    let api: any EarbriefAPI
    let me: Me
    /// Opens the Your mix tab.
    let changeMix: () -> Void

    var body: some View {
        content
            .toolbar(.hidden, for: .navigationBar)
            .task { await model.load() }
    }

    @ViewBuilder private var content: some View {
        let today = model.today(me: me, now: services.now())
        switch model.todayState(today: today, onPhone: services.saved.isOnPhone) {
        case .loading:
            ProgressView()
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Theme.background)
        case .episode(let episode, let note):
            EpisodeScreen(
                episode: episode, detail: detail(episode.id), note: note, today: today,
                services: services, reload: reload)
        case .making:
            MakingScreen(model: MakingModel(api: api, episodes: model), changeMix: changeMix, reload: reload)
        case .missed(_, let kept):
            let missed = model.missed ?? today
            AbsentScreen(
                title: TodayState.missedTitle, text: TodayState.missedText(missed, today: today),
                also: me.listener?.delivery, retry: nil, card: card(kept, today: today), reload: reload)
        case .offline(let offline, let kept):
            AbsentScreen(
                title: offline.title, text: offline.text, also: nil, retry: { Task { await reload() } },
                card: card(kept, today: today), reload: reload)
        }
    }

    private func reload() async { await model.load() }

    private func detail(_ id: Int) -> EpisodeDetail? {
        model.newestDetail?.id == id ? model.newestDetail : services.saved.detail(id)
    }

    private func card(_ episode: Episode?, today: String) -> SavedEpisodeCard? {
        episode.map { episode in
            let blocks = detail(episode.id).map(StoryBlock.from) ?? StoryBlock.from(episode)
            return SavedEpisodeCard(episode: episode, blocks: blocks, today: today) {
                services.open(episodeID: episode.id)
            }
        }
    }
}

private struct EpisodeScreen: View {
    let episode: Episode
    let detail: EpisodeDetail?
    let note: String?
    let today: String
    let services: PlayerServices
    let reload: () async -> Void
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let blocks = detail.map(StoryBlock.from) ?? StoryBlock.from(episode)
        FillingScreen(color: Theme.signal, reload: reload) { height in
            BlockColumn(height: height) {
                header(blocks)
                ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                    row(block).blockWeight(block.seconds)
                }
            }
        }
        .foregroundStyle(Theme.onSignal)
    }

    private func header(_ blocks: [StoryBlock]) -> some View {
        let line =
            note
            ?? CountWords.line(
                stories: blocks.count, seconds: episode.durationSeconds ?? detail?.durationSeconds)
        let layout =
            typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 16))
            : AnyLayout(HStackLayout(alignment: .bottom, spacing: 16))
        return layout {
            VStack(alignment: .leading, spacing: 10) {
                ScreenHeading(text: DayWords.heading(episode.date, today: today))
                if let line {
                    Text(line).themeFont(.body).fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Button { services.open(episodeID: episode.id) } label: {
                Image(systemName: "play.fill")
                    .font(.system(size: 30))
                    .foregroundStyle(Theme.signal)
                    .frame(width: 76, height: 76)
                    .background(Theme.playerBackground, in: Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(DayWords.playLabel(episode.date, today: today))
        }
        .padding(.horizontal, Theme.pageMargin)
        .padding(.top, 20)
        .padding(.bottom, 20)
    }

    @ViewBuilder private func row(_ block: StoryBlock) -> some View {
        if let segmentID = block.segmentID {
            Button { services.open(episodeID: episode.id, atStory: segmentID) } label: { face(block) }
                .buttonStyle(.plain)
                .accessibilityLabel(block.spokenLabel)
        } else {
            face(block).accessibilityHidden(true)
        }
    }

    private func face(_ block: StoryBlock) -> some View {
        let layout =
            typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 4))
            : AnyLayout(HStackLayout(spacing: 14))
        return layout {
            if let title = block.title {
                Text(title)
                    .themeFont(.story)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Text(PlayerView.clock(block.seconds)).themeFont(.time)
            }
        }
        .padding(.horizontal, Theme.pageMargin)
        .padding(.vertical, block.title == nil ? 0 : 8)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .foregroundStyle(Theme.color(.onSection))
        .background(Theme.section(block.section?.key))
        .contentShape(Rectangle())
    }
}

private struct MakingScreen: View {
    @State var model: MakingModel
    let changeMix: () -> Void
    let reload: () async -> Void

    var body: some View {
        FillingScreen(color: Theme.signal, reload: reload) { height in
            BlockColumn(height: height) {
                VStack(alignment: .leading, spacing: 14) {
                    ScreenHeading(text: model.title)
                    if let message = model.message {
                        Text(message).themeFont(.body).fixedSize(horizontal: false, vertical: true)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, Theme.pageMargin)
                .padding(.top, 20)
                .padding(.bottom, 24)
                ForEach(model.chosen, id: \.key) { topic in
                    Text(topic.name)
                        .themeFont(.story)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, Theme.pageMargin)
                        .padding(.vertical, 8)
                        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
                        .foregroundStyle(Theme.color(.onSection))
                        .background(Theme.section(topic.section?.key))
                        .blockWeight(1)
                }
                Button(action: changeMix) {
                    HStack {
                        Text(model.mixTitle)
                            .themeFont(.button)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer()
                        Image(systemName: "chevron.right").accessibilityHidden(true)
                    }
                    .padding(.horizontal, Theme.pageMargin)
                    .padding(.vertical, 8)
                    .frame(maxWidth: .infinity, minHeight: 76)
                    .foregroundStyle(Theme.onPlayer)
                    .background(Theme.playerBackground)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
        .foregroundStyle(Theme.onSignal)
        .task { await model.run() }
        .onChange(of: model.message) { _, message in
            if let message { AccessibilityNotification.Announcement(message).post() }
        }
    }
}

/// No episode to show: a missed day or no network, with the saved episode below when there is one.
private struct AbsentScreen: View {
    let title: String
    let text: String
    let also: String?
    let retry: (() -> Void)?
    let card: SavedEpisodeCard?
    let reload: () async -> Void

    var body: some View {
        FillingScreen(color: Theme.panel, reload: reload) { height in
            VStack(alignment: .leading, spacing: 0) {
                ScreenHeading(text: title)
                Text(text)
                    .themeFont(.body)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.top, 14)
                if let also {
                    Text(also).themeFont(.body).fixedSize(horizontal: false, vertical: true).padding(.top, 14)
                }
                if let retry {
                    Button(action: retry) {
                        Text("Try again")
                            .themeFont(.button)
                            .padding(.horizontal, 20)
                            .frame(minHeight: 48)
                            .overlay(RoundedRectangle(cornerRadius: 12).stroke(Theme.text, lineWidth: 2))
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .padding(.top, 20)
                }
                if let card {
                    Spacer(minLength: 24)
                    card
                }
            }
            .padding(.horizontal, Theme.pageMargin)
            .padding(.top, 20)
            .padding(.bottom, 20)
            .frame(maxWidth: .infinity, minHeight: height, alignment: .topLeading)
        }
        .foregroundStyle(Theme.text)
    }
}
