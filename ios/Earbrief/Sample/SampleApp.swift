// The app put together on sample data, and the step that opens the asked-for screen.
#if DEBUG
import SwiftUI

@MainActor
struct SampleApp {
    let request: SampleRequest
    let api: any EarbriefAPI
    let services: PlayerServices
    let auth: AuthModel
    let mix = MixModels()
    let onboarding: OnboardingModel?

    init(request: SampleRequest) {
        self.request = request
        let data = SampleData(scenario: request.scenario)
        let api = SampleAPI(data: data, screen: request.screen)
        self.api = api
        // A new temporary directory each launch, so nothing is read from an earlier one.
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent("sample-\(UUID().uuidString)")
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [NoNetworkProtocol.self]
        let audio = directory.appendingPathComponent("audio")
        let downloads = DownloadStore(directory: audio, session: URLSession(configuration: configuration))
        let saved = SavedEpisodes(fileURL: directory.appendingPathComponent("saved.json"), downloads: downloads)
        Self.prepare(data, audio: audio, saved: saved)
        let services = PlayerServices(
            api: api,
            queue: ListenQueue(api: api, fileURL: directory.appendingPathComponent("listen-queue.json")),
            downloads: downloads,
            reachability: data.isOffline ? NoNetwork() : nil,
            saved: saved,
            now: { SampleData.now },
            makeAudioPlayer: { SilentAudioPlayer() },
            makeNowPlaying: { SilentNowPlaying() },
            makeRemote: { SilentRemoteCommands() })
        self.services = services
        let auth = AuthModel(
            api: api, tokens: MemoryTokenStore(token: request.screen.isSignedOut ? nil : "sample"))
        onboarding =
            request.screen.isSignUp
            ? OnboardingModel(api: api, timeZone: "America/New_York", copy: { _ in }, refresh: { nil })
            : nil
        auth.onSessionEnd = { services.clearLocalData() }
        self.auth = auth
    }

    /// What was "loaded before": the files on the phone and, with no network, the saved list.
    private static func prepare(_ data: SampleData, audio: URL, saved: SavedEpisodes) {
        try? FileManager.default.createDirectory(at: audio, withIntermediateDirectories: true)
        for id in data.onPhone {
            FileManager.default.createFile(
                atPath: audio.appendingPathComponent("\(id).mp3").path, contents: Data())
        }
        guard data.isOffline else {
            for id in data.onPhone {
                if let detail = data.details[id] { saved.save(detail: detail, ticket: saved.ticket) }
            }
            return
        }
        saved.save(list: EpisodeList(episodes: data.episodes), ticket: saved.ticket)
        for id in data.onPhone {
            if let detail = data.details[id] { saved.save(detail: detail, ticket: saved.ticket) }
        }
    }

    /// Starts the newest episode for the screens that need one: the mini player in its first story,
    /// so it has a section colour, Now playing in its second, or in traffic and weather where there
    /// is one.
    func showScreen() async {
        if request.screen.isSignedOut { return await showSignedOut() }
        if let onboarding { return await showSignUp(onboarding) }
        if request.scenario == .unsaved { await tapATopic() }
        guard request.screen.plays, let newest = try? await api.episodes().first else { return }
        // Let the tabs appear first, or the cover has nothing to come up over.
        try? await Task.sleep(for: .milliseconds(600))
        let load = services.open(episodeID: newest.id)
        if request.screen == .mini { services.isNowPlayingShown = false }
        await load.value
        guard let model = services.current else { return }
        let segments = model.segments
        let weather = PlayingScreen.listed(segments).first { segments[$0].segmentID == nil }
        let chapter = request.screen == .mini ? 1 : weather ?? 2
        model.jump(toChapter: chapter)
        if request.screen == .why, segments.indices.contains(chapter) {
            // Let the cover settle, or the sheet has nothing to come up over.
            try? await Task.sleep(for: .milliseconds(600))
            model.sourcesStory = segments[chapter]
        }
    }
}

extension SampleApp {
    fileprivate func showSignedOut() async {
        // The launch check, which would put sign-in back as it was.
        await auth.start()
        if request.screen == .signInLink { auth.showPasteField() }
        if request.screen == .noInvite { await auth.signInWithApple(identityToken: "sample", nonce: "sample") }
    }

    /// Walks sign-up to the asked-for step.
    fileprivate func showSignUp(_ model: OnboardingModel) async {
        await model.loadTopics()
        guard request.screen != .pickTopics else { return }
        await model.nextFromTopics()
        guard request.screen == .connect else { return }
        model.app = .overcast
        await model.makeEpisode()
    }

    /// A tap the server refuses, so that the screen shows a save that failed.
    fileprivate func tapATopic() async {
        // Let Your mix make its models and load them.
        try? await Task.sleep(for: .milliseconds(900))
        let topics = mix.models(auth: auth, api: api).topics
        await topics.load()
        topics.tap("science")
    }
}

struct SampleRootView: View {
    let sample: SampleApp

    var body: some View {
        RootView(
            auth: sample.auth, api: sample.api, services: sample.services,
            initialTab: sample.request.screen.tab, initialMixPath: sample.request.screen.mixPath,
            mix: sample.mix, onboarding: sample.onboarding
        )
        .task { await sample.showScreen() }
    }
}
#endif
