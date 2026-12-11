import SwiftUI

/// Which screen the auth state shows. Pure, so a test can check the routing.
enum AppRoute: Equatable {
    case checking, signedOut, noListener, onboarding, home

    static func `for`(_ state: AuthModel.State) -> AppRoute {
        switch state {
        case .checking: .checking
        case .signedOut: .signedOut
        case .signedIn(let me):
            switch me.listener?.started {
            case nil: .noListener
            case false?: .onboarding
            case true?: .home
            }
        }
    }
}

struct RootView: View {
    let auth: AuthModel
    let api: any EarbriefAPI
    let services: PlayerServices

    var body: some View {
        switch AppRoute.for(auth.state) {
        case .checking:
            VStack(spacing: 16) {
                if let error = auth.loadError {
                    Text(error).multilineTextAlignment(.center)
                    Button("Try again") { Task { await auth.start() } }
                } else {
                    ProgressView()
                }
            }
            .padding()
            .task { await auth.start() }
        case .signedOut:
            SignInView(auth: auth)
        case .noListener:
            NavigationStack {
                VStack(spacing: 16) {
                    Text("This account has no listener yet.")
                    Button("Sign out") { Task { await auth.signOut() } }
                }
                .padding()
                .navigationTitle("Earbrief")
            }
        case .onboarding:
            OnboardingView(auth: auth, api: api)
        case .home:
            if case .signedIn(let me) = auth.state {
                HomeView(auth: auth, api: api, services: services, me: me)
            }
        }
    }
}

struct HomeView: View {
    let auth: AuthModel
    let api: any EarbriefAPI
    let services: PlayerServices
    let me: Me
    /// The Episodes stack; the player closes when its screen is popped off it.
    @State private var episodesPath: [Episode] = []

    var body: some View {
        TabView {
            NavigationStack(path: $episodesPath) { EpisodesView(model: EpisodesModel(api: api), services: services) }
                .onChange(of: episodesPath) { _, path in
                    if path.isEmpty { services.closeCurrent() }
                }
                .tabItem { Label("Episodes", systemImage: "headphones") }
            NavigationStack { TopicsView(model: TopicsModel(api: api)) }
                .tabItem { Label("Topics", systemImage: "list.bullet") }
            NavigationStack { RulesView(model: RulesModel(api: api)) }
                .tabItem { Label("Rules", systemImage: "slider.horizontal.3") }
            NavigationStack { SettingsView(auth: auth, api: api, me: me) }
                .tabItem { Label("Settings", systemImage: "gearshape") }
        }
        // A session is live here: flush what is waiting, and again whenever the network returns.
        .task { services.sessionBegan(reachability: NetworkReachability()) }
    }
}
