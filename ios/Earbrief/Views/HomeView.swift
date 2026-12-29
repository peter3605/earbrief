// The signed-in shell (EAR-B49, decision 0038): three tabs, our tab bar, the mini player above it
// and the Now playing cover. The bar sits below the tabs rather than over them, so every screen in
// a tab, pushed ones too, ends above it and scrolls clear.
import SwiftUI

struct HomeView: View {
    let auth: AuthModel
    let api: any EarbriefAPI
    @Bindable var services: PlayerServices
    let me: Me
    @State private var tabs: AppTabs
    @State private var keyboardShown = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    init(
        auth: AuthModel, api: any EarbriefAPI, services: PlayerServices, me: Me,
        tabs: AppTabs
    ) {
        self.auth = auth
        self.api = api
        self.services = services
        self.me = me
        _tabs = State(initialValue: tabs)
    }

    var body: some View {
        VStack(spacing: 0) {
            TabView(selection: $tabs.selected) {
                stack(.today) { TodayView(model: EpisodesModel(api: api), services: services) }
                stack(.earlier) { EpisodesView(model: EpisodesModel(api: api), services: services) }
                stack(.mix) { YourMixView(auth: auth, api: api, me: me) }
            }
            // With the keyboard up the bar would ride on top of it; the system's hides behind it.
            if !keyboardShown {
                bottomBar
            }
        }
        .background(Theme.background)
        .fullScreenCover(isPresented: $services.isNowPlayingShown) {
            NowPlayingCover(services: services)
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillShowNotification)) { _ in
            keyboardShown = true
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillHideNotification)) { _ in
            keyboardShown = false
        }
        // A session is live here: flush what is waiting, and again whenever the network returns.
        .task { services.sessionBegan(reachability: services.reachability) }
    }

    private func stack(_ value: AppTab, @ViewBuilder content: () -> some View) -> some View {
        NavigationStack { content().toolbar(.hidden, for: .tabBar) }
            .toolbar(.hidden, for: .tabBar)
            .tag(value)
    }

    private var bottomBar: some View {
        let state = MiniPlayerState.make(
            detail: services.current?.detail, chapter: services.current?.currentChapter ?? 0,
            isPlaying: services.current?.isPlaying ?? false,
            nowPlayingShown: services.isNowPlayingShown)
        return VStack(spacing: 0) {
            if let state {
                MiniPlayer(
                    state: state, open: { services.isNowPlayingShown = true },
                    toggle: { services.current?.togglePlay() }
                )
                .transition(.opacity)
            }
            AppTabBar(selection: $tabs.selected)
        }
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.2), value: state != nil)
    }
}
