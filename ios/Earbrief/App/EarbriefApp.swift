import SwiftUI

@main
struct EarbriefApp: App {
    @State private var auth: AuthModel
    private let api: any EarbriefAPI

    init() {
        let tokens = KeychainTokenStore()
        let api = APIClient(baseURL: Self.baseURL, tokens: tokens)
        self.api = api
        _auth = State(initialValue: AuthModel(api: api, tokens: tokens))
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
                RootView(auth: auth, api: api)
            }
        }
    }
}
