// The app put together on sample data, and the step that opens the asked-for screen.
#if DEBUG
import SwiftUI

@MainActor
struct SampleApp {
    let request: SampleRequest
    let api: any EarbriefAPI
    let services: PlayerServices
    let auth: AuthModel

    init(request: SampleRequest) {
        self.request = request
        let data = SampleData(scenario: request.scenario)
        let api = SampleAPI(data: data)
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
        let auth = AuthModel(api: api, tokens: MemoryTokenStore(token: "sample"))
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

struct SampleRootView: View {
    let sample: SampleApp

    var body: some View {
        RootView(
            auth: sample.auth, api: sample.api, services: sample.services,
            initialTab: sample.request.screen.tab
        )
        .task { await sample.showScreen() }
    }
}
#endif
