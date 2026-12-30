import SwiftUI

@main
struct EarbriefApp: App {
    @State private var auth: AuthModel
    @Environment(\.scenePhase) private var scenePhase
    private let api: any EarbriefAPI
    private let services: PlayerServices
#if DEBUG
    private var sample: SampleApp?
#endif

    init() {
        Theme.applyBarAppearance()
#if DEBUG
        do {
            if let request = try SampleRequest.parse(ProcessInfo.processInfo.arguments) {
                let sample = SampleApp(request: request)
                self.sample = sample
                api = sample.api
                services = sample.services
                _auth = State(initialValue: sample.auth)
                return
            }
        } catch let invalid as SampleRequest.Invalid {
            fatalError(invalid.message)
        } catch {
            fatalError("\(error)")
        }
#endif
        let tokens = KeychainTokenStore()
        let api = APIClient(baseURL: Self.baseURL, tokens: tokens)
        self.api = api
        let downloads = DownloadStore(directory: DownloadStore.defaultDirectory())
        let saved = SavedEpisodes(fileURL: SavedEpisodes.defaultFileURL(), downloads: downloads)
        let services = PlayerServices(
            api: api,
            queue: ListenQueue(
                api: api, fileURL: ListenQueue.defaultFileURL()),
            downloads: downloads, saved: saved)
        self.services = services
        let auth = AuthModel(api: api, tokens: tokens, saved: saved)
        auth.onSessionEnd = { services.clearLocalData() }
        _auth = State(initialValue: auth)
    }

    @ViewBuilder
    private var root: some View {
#if DEBUG
        if let sample {
            SampleRootView(sample: sample)
        } else {
            RootView(auth: auth, api: api, services: services)
        }
#else
        RootView(auth: auth, api: api, services: services)
#endif
    }

    /// From the EarbriefAPIBaseURL Info.plist key, set by the EARBRIEF_API_BASE_URL build setting.
    static var baseURL: URL {
        let configured = Bundle.main.object(forInfoDictionaryKey: "EarbriefAPIBaseURL") as? String
        return URL(string: configured ?? "") ?? URL(string: "https://earbrief.peterho.dev")!
    }

    var body: some Scene {
        WindowGroup {
            if ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil {
                // The unit tests host the app; keep it from touching the Keychain or network.
                Color.clear
            } else {
                root
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .background { services.queue.didEnterBackground() }
        }
    }
}
