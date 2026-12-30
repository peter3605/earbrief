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
    @State private var mixPath: [MixRoute]
    @State private var mix: MixModels
    @State private var keyboardShown = false
    @State private var shared = SharedEpisodes()
    @Environment(\.scenePhase) private var scenePhase

    init(
        auth: AuthModel, api: any EarbriefAPI, services: PlayerServices, me: Me,
        tabs: AppTabs, mixPath: [MixRoute] = [], mix: MixModels? = nil
    ) {
        self.auth = auth
        self.api = api
        self.services = services
        self.me = me
        _tabs = State(initialValue: tabs)
        _mixPath = State(initialValue: mixPath)
        _mix = State(initialValue: mix ?? MixModels())
    }

    var body: some View {
        let episodes = shared.model(auth: auth, api: api, services: services)
        VStack(spacing: 0) {
            TabView(selection: $tabs.selected) {
                stack(.today) {
                    TodayView(
                        model: episodes, services: services, api: api, me: me,
                        changeMix: { tabs.selected = .mix })
                }
                stack(.earlier) { EpisodesView(model: episodes, services: services, me: me) }
                NavigationStack(path: $mixPath) {
                    let models = mix.models(auth: auth, api: api)
                    YourMixView(
                        auth: auth, api: api, topics: models.topics, words: models.words,
                        importing: models.importing
                    )
                    .toolbar(.hidden, for: .tabBar)
                }
                .toolbar(.hidden, for: .tabBar)
                .tag(AppTab.mix)
            }
            // With the keyboard up the bar would ride on top of it; the system's hides behind it.
            if !keyboardShown {
                BottomBar(services: services, selection: $tabs.selected)
            }
        }
        .background(Theme.background)
        .fullScreenCover(isPresented: $services.isNowPlayingShown) {
            NowPlayingCover(services: services, timeZone: me.listener?.timeZone)
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillShowNotification)) { _ in
            keyboardShown = true
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillHideNotification)) { _ in
            keyboardShown = false
        }
        // A session is live here: flush what is waiting, and again whenever the network returns.
        .task { services.sessionBegan(reachability: services.reachability) }
        // Coming to the front and the network returning each load the list again.
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { Task { await episodes.load() } }
        }
        .onChange(of: services.networkReturns) { Task { await episodes.load() } }
    }

    private func stack(_ value: AppTab, @ViewBuilder content: () -> some View) -> some View {
        NavigationStack { content().toolbar(.hidden, for: .tabBar) }
            .toolbar(.hidden, for: .tabBar)
            .tag(value)
    }
}

/// Makes the list Today and Earlier share, once.
@MainActor
private final class SharedEpisodes {
    private var made: EpisodesModel?

    func model(auth: AuthModel, api: any EarbriefAPI, services: PlayerServices) -> EpisodesModel {
        if let made { return made }
        let model = EpisodesModel(api: api, saved: services.saved, hasNetwork: { services.hasNetwork })
        model.beforeLoad = { await auth.recheck() }
        made = model
        return model
    }
}

/// Makes Your mix's models once and holds them as long as the shell, so that a save or an import
/// outlives leaving the tab.
@MainActor
final class MixModels {
    typealias Models = (topics: TopicsModel, words: RulesModel, importing: ImportModel)
    private var made: Models?

    func models(auth: AuthModel, api: any EarbriefAPI) -> Models {
        if let made { return made }
        let models: Models = (
            TopicsModel(api: api, isLive: auth.liveLogin()), RulesModel(api: api, isLive: auth.liveLogin()),
            ImportModel(api: api, isLive: auth.liveLogin()))
        made = models
        return models
    }
}

/// The mini player over the tab bar. A view of its own, so that what changes as an episode plays
/// does not redraw the tabs.
private struct BottomBar: View {
    let services: PlayerServices
    @Binding var selection: AppTab
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        let state = MiniPlayerState.make(
            detail: services.current?.detail, chapter: services.current?.currentChapter ?? 0,
            isPlaying: services.current?.isPlaying ?? false,
            nowPlayingShown: services.isNowPlayingShown)
        VStack(spacing: 0) {
            if let state {
                MiniPlayer(
                    state: state, open: { services.isNowPlayingShown = true },
                    toggle: { services.current?.togglePlay() }
                )
                .transition(.opacity)
            }
            AppTabBar(selection: $selection)
        }
        .animation(reduceMotion ? nil : .easeInOut(duration: 0.2), value: state != nil)
    }
}
