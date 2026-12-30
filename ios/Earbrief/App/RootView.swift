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
    var initialTab: AppTab = .today
    var initialMixPath: [MixRoute] = []
    /// Handed in by the sample screens, which tap a topic on them.
    var mix: MixModels? = nil

    var body: some View {
        screen
            .themeFont(.body)
            .foregroundStyle(Theme.text)
            .tint(Theme.primary)
    }

    @ViewBuilder
    private var screen: some View {
        switch AppRoute.for(auth.state) {
        case .checking:
            VStack(spacing: 16) {
                if let error = auth.loadError {
                    Text(error).multilineTextAlignment(.center)
                    Button("Try again") { Task { await auth.start() } }
                        .frame(minHeight: 44)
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
                HomeView(
                    auth: auth, api: api, services: services, me: me, tabs: AppTabs(initialTab),
                    mixPath: initialMixPath, mix: mix)
            }
        }
    }
}
