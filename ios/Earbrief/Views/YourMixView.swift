// The Your mix tab (EAR-B52, docs/specs/ios-app.md): the topics, "In your own words" and the way
// to Settings. A tap saves; there is no Save button.
import SwiftUI

/// The screens under Your mix.
enum MixRoute: Hashable {
    case settings, anotherApp, timeZone, importShows, apple
}

struct YourMixView: View {
    let auth: AuthModel
    let api: any EarbriefAPI
    let topics: TopicsModel
    @Bindable var words: RulesModel
    let importing: ImportModel
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        MixPage(spacing: 20) {
            heading
            topicsBlock
            wordsBlock
        }
        .refreshable { await load() }
        .task { await load() }
        .navigationTitle("Your mix")
        .navigationDestination(for: MixRoute.self) { route in
            switch route {
            case .settings: SettingsView(auth: auth, importing: importing)
            case .anotherApp: AnotherAppView(api: api)
            case .timeZone: TimeZoneView(auth: auth, api: api)
            case .importShows: ImportView(model: importing)
            case .apple: AppleLinkView(auth: auth)
            }
        }
    }

    private func load() async {
        async let loadedTopics: Void = topics.load()
        async let loadedWords: Void = words.load()
        _ = await (loadedTopics, loadedWords)
    }

    private var heading: some View {
        VStack(alignment: .leading, spacing: 6) {
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .firstTextBaseline) {
                    Text("Your mix").themeFont(.display).lineLimit(1).accessibilityAddTraits(.isHeader)
                    Spacer(minLength: 12)
                    settingsLink
                }
                VStack(alignment: .leading, spacing: 4) {
                    ScreenHeading(text: "Your mix")
                    settingsLink
                }
            }
            Text("Changes start with your next episode.")
                .themeFont(.body)
                .foregroundStyle(Theme.faint)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var settingsLink: some View {
        NavigationLink(value: MixRoute.settings) {
            Text("Settings")
                .underline()
                .themeFont(.button)
                .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    @ViewBuilder private var topicsBlock: some View {
        VStack(alignment: .leading, spacing: 10) {
            if !topics.topics.isEmpty {
                WrapLayout {
                    ForEach(topics.topics, id: \.key) { topic in
                        TopicChip(
                            name: topic.name, sectionKey: topic.section?.key, hint: topic.description,
                            isOn: topics.chosen.contains(topic.key)
                        ) { topics.tap(topic.key) }
                    }
                }
            }
            if let message = topics.message { WarningLine(text: message) }
            if let error = topics.loadError {
                failure(error) { await topics.load() }
            } else if !topics.loaded {
                ProgressView().frame(maxWidth: .infinity)
            }
        }
    }

    private var wordsBlock: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("In your own words")
                .themeFont(.heading)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            entry
            if let message = words.message {
                Text(message).themeFont(.body).fixedSize(horizontal: false, vertical: true)
            }
            if let error = words.loadError {
                failure(error) { await words.load() }
            } else if !words.loaded {
                ProgressView().frame(maxWidth: .infinity)
            } else if words.rows.isEmpty {
                Text("Nothing yet.").themeFont(.body).foregroundStyle(Theme.faint)
            }
            VStack(alignment: .leading, spacing: 0) {
                ForEach(words.rows) { row in
                    self.row(row)
                    Hairline()
                }
            }
        }
    }

    private var entry: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 8))
            : AnyLayout(HStackLayout(alignment: .bottom, spacing: 8))
        return layout {
            BoxedField(label: "Say what you want to change", prompt: "Less celebrity news", text: $words.draft)
                .onChange(of: words.draft) { _, draft in
                    if draft.count > RulesModel.maxText { words.draft = String(draft.prefix(RulesModel.maxText)) }
                }
            Button { Task { await words.add() } } label: {
                if words.isWorking {
                    ProgressView().tint(Theme.color(Theme.disabledTextRole))
                } else {
                    Text("Add")
                }
            }
            .buttonStyle(BesideFieldButtonStyle())
            .disabled(!words.canAdd)
            .accessibilityLabel("Add")
            .accessibilityValue(words.isWorking ? "Working" : "")
        }
    }

    @ViewBuilder private func row(_ row: WordsRow) -> some View {
        switch row {
        case .setting(let preferenceID, let index, let text, let active):
            Toggle(isOn: Binding(
                get: { active },
                set: { _ in Task { await words.toggle(preferenceID: preferenceID, index: index) } })
            ) {
                Text(text)
                    .themeFont(.link)
                    .foregroundStyle(active ? Theme.text : Theme.faint)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.vertical, 8)
            }
            .toggleStyle(RowSwitchStyle())
        case .unread(_, let text):
            VStack(alignment: .leading, spacing: 4) {
                Text("\u{201C}\(text)\u{201D}").themeFont(.link)
                Text("We couldn't turn this into a change. Try saying it another way.")
                    .themeFont(.body)
                    .foregroundStyle(Theme.faint)
            }
            .fixedSize(horizontal: false, vertical: true)
            .padding(.vertical, 12)
            .frame(maxWidth: .infinity, minHeight: 64, alignment: .leading)
            .accessibilityElement(children: .combine)
        }
    }

    private func failure(_ sentence: String, retry: @escaping () async -> Void) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            WarningLine(text: sentence)
            Button { Task { await retry() } } label: {
                Text("Try again").underline().themeFont(.button)
                    .frame(minHeight: Theme.minTarget)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
        }
    }
}
