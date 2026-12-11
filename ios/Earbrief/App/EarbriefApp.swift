import SwiftUI

@main
struct EarbriefApp: App {
    @State private var auth: AuthModel
    @Environment(\.scenePhase) private var scenePhase
    private let api: any EarbriefAPI
    private let services: PlayerServices

    init() {
        let tokens = KeychainTokenStore()
        let api = APIClient(baseURL: Self.baseURL, tokens: tokens)
        self.api = api
        let services = PlayerServices(
            api: api,
            queue: ListenQueue(
                api: api, fileURL: ListenQueue.defaultFileURL()),
            downloads: DownloadStore(directory: DownloadStore.defaultDirectory()))
        self.services = services
        let auth = AuthModel(api: api, tokens: tokens)
        auth.onSessionEnd = { services.clearLocalData() }
        _auth = State(initialValue: auth)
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
                RootView(auth: auth, api: api, services: services)
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .background { services.queue.didEnterBackground() }
        }
    }
}
