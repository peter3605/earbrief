// Sign-up's three screens (docs/specs/ios-app.md, "Sign-in and sign-up"): the topics, where to
// listen, and the private link for another app. The state is in `OnboardingModel`.
import SwiftUI

struct OnboardingView: View {
    let auth: AuthModel
    @State private var model: OnboardingModel
    @State private var pickingZone = false

    init(auth: AuthModel, api: any EarbriefAPI) {
        self.auth = auth
        _model = State(
            initialValue: OnboardingModel(
                api: api, isLive: auth.liveLogin(), refresh: { await auth.refresh() }))
    }

    /// For the sample screens, which hand in a model already on their step.
    init(auth: AuthModel, model: OnboardingModel) {
        self.auth = auth
        _model = State(initialValue: model)
    }

    var body: some View {
        NavigationStack {
            Group {
                switch model.step {
                case .topics: TopicsStep(auth: auth, model: model)
                case .app: AppStep(model: model, changeZone: { pickingZone = true })
                case .connect: ConnectStep(model: model)
                }
            }
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(isPresented: $pickingZone) { SignUpZoneView(model: model) }
        }
    }
}

/// A step's page: the words scroll and the signal footer stays at the bottom. At the largest text
/// sizes the footer scrolls with them, or it would leave no room.
private struct StepPage<Content: View, Footer: View>: View {
    let message: String?
    /// The id of a field to keep in sight above the footer and the keyboard.
    var field: String? = nil
    @ViewBuilder let content: Content
    @ViewBuilder let footer: Footer
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        ScrollViewReader { page in
            ScrollView {
                VStack(spacing: 0) {
                    VStack(alignment: .leading, spacing: 16) { content }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, Theme.pageMargin)
                        .padding(.vertical, 12)
                    if typeSize.isAccessibilitySize { pinned }
                }
            }
            .scrollDismissesKeyboard(.interactively)
            .clipped()
            .safeAreaInset(edge: .bottom, spacing: 0) {
                if !typeSize.isAccessibilitySize { pinned }
            }
            .onChange(of: field) { _, field in
                guard let field else { return }
                Task {
                    // After the keyboard has made the page shorter.
                    try? await Task.sleep(for: .milliseconds(350))
                    withAnimation { page.scrollTo(field, anchor: .bottom) }
                }
            }
        }
        .background(Theme.background.ignoresSafeArea())
        .foregroundStyle(Theme.text)
        .themeFont(.body)
    }

    private var pinned: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let message {
                WarningLine(text: message)
                    .padding(.horizontal, Theme.pageMargin)
                    .padding(.vertical, 8)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Theme.background)
            }
            VStack(spacing: 12) { footer }
                .frame(maxWidth: .infinity)
                .padding(.horizontal, Theme.pageMargin)
                .padding(.top, 14)
                .padding(.bottom, 16)
                .background(Theme.signal.ignoresSafeArea(edges: .bottom))
        }
    }
}

/// "Step 1 of 2" with the way out or back opposite.
private struct StepHeader: View {
    let step: Int
    let action: String
    var isShown = true
    let tap: () -> Void

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack {
                count
                Spacer(minLength: 12)
                button
            }
            VStack(alignment: .leading, spacing: 0) {
                count
                button
            }
        }
    }

    private var count: some View {
        Text("Step \(step) of 2").foregroundStyle(Theme.faint)
    }

    @ViewBuilder private var button: some View {
        if isShown {
            Button(action: tap) {
                Text(action)
                    .underline()
                    .themeFont(.button)
                    .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
        }
    }
}

/// The heading of a step, which wraps instead of growing past the screen.
private struct StepHeading: View {
    let text: String

    var body: some View {
        HeadingText(text: text, role: .question)
            .dynamicTypeSize(...DynamicTypeSize.accessibility2)
    }
}

private struct TopicsStep: View {
    let auth: AuthModel
    @Bindable var model: OnboardingModel
    @FocusState private var typing: Bool
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        StepPage(message: model.shownMessage, field: typing ? "want" : nil) {
            StepHeader(step: 1, action: "Sign out") { Task { await auth.signOut() } }
            StepHeading(text: "What do you want to hear about?")
            topics
            VStack(alignment: .leading, spacing: 6) {
                Text("Anything more specific?")
                    .themeFont(.button)
                    .accessibilityHidden(true)
                BoxedField(
                    label: "Anything more specific?", prompt: "More about batteries", text: $model.want,
                    radius: 12, focus: $typing)
            }
            .id("want")
        } footer: {
            if !typeSize.isAccessibilitySize {
                TopicStrip(keys: model.chosenTopics.map { $0.section?.key })
            }
            Button {
                typing = false
                Task { await model.nextFromTopics() }
            } label: {
                HStack(spacing: 8) {
                    if model.isWorking { ProgressView().tint(Theme.onPlayer) }
                    Text(model.continueTitle)
                }
            }
            .buttonStyle(InkButtonStyle())
            .disabled(!model.canContinue)
        }
        .onChange(of: model.want) { _, text in
            if text.count > OnboardingModel.maxText { model.want = String(text.prefix(OnboardingModel.maxText)) }
        }
        .task { await model.loadTopics() }
    }

    @ViewBuilder private var topics: some View {
        if model.topics.loaded {
            let columns = typeSize.isAccessibilitySize ? 1 : 2
            let all = model.topics.topics
            VStack(spacing: 8) {
                ForEach(Array(stride(from: 0, to: all.count, by: columns)), id: \.self) { start in
                    HStack(spacing: 8) {
                        ForEach(start..<start + columns, id: \.self) { index in
                            if index < all.count {
                                chip(all[index])
                            } else {
                                Color.clear.frame(maxWidth: .infinity).accessibilityHidden(true)
                            }
                        }
                    }
                    .fixedSize(horizontal: false, vertical: true)
                }
            }
        } else if let error = model.topics.loadError {
            WarningLine(text: error)
            Button("Try again") { Task { await model.loadTopics() } }
                .buttonStyle(OutlinedButtonStyle())
        } else {
            ProgressView().frame(maxWidth: .infinity)
        }
    }

    private func chip(_ topic: Topic) -> some View {
        TopicChip(
            name: topic.name, sectionKey: topic.section?.key, hint: topic.description,
            isOn: model.topics.chosen.contains(topic.key), isLarge: true
        ) { model.toggle(topic.key) }
    }
}

/// One equal block for each chosen topic, in its section's colour.
private struct TopicStrip: View {
    let keys: [String?]

    var body: some View {
        HStack(spacing: Theme.blockGap) {
            ForEach(Array(keys.enumerated()), id: \.offset) { _, key in Theme.section(key) }
        }
        .frame(maxWidth: .infinity)
        .frame(height: 22)
        .clipShape(RoundedRectangle(cornerRadius: 5))
        .accessibilityHidden(true)
    }
}

private struct AppStep: View {
    let model: OnboardingModel
    let changeZone: () -> Void

    var body: some View {
        StepPage(message: model.shownMessage) {
            StepHeader(step: 2, action: "Back", isShown: !model.isStarted) { model.back() }
            StepHeading(text: "Where do you want to listen?")
            VStack(spacing: 8) {
                ForEach(PodcastApp.allCases, id: \.self) { app in
                    AppRow(app: app, isChosen: model.app == app) { model.app = app }
                }
            }
            .disabled(model.isWorking || model.isStarted)
            Text("Other apps use a private link. Anyone who has it can hear your episodes, so don't share it.")
                .foregroundStyle(Theme.muted)
                .fixedSize(horizontal: false, vertical: true)
            VStack(spacing: 0) {
                Hairline()
                ViewThatFits(in: .horizontal) {
                    HStack {
                        zone.lineLimit(1)
                        Spacer(minLength: 12)
                        change
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        zone.fixedSize(horizontal: false, vertical: true)
                        change
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.vertical, 6)
                .frame(minHeight: Theme.buttonHeight)
            }
        } footer: {
            Button {
                Task { await model.makeEpisode() }
            } label: {
                HStack(spacing: 8) {
                    if model.isWorking { ProgressView().tint(Theme.onPlayer) }
                    Text(model.isStarted ? "Go to my episode" : "Make my episode")
                }
            }
            .buttonStyle(InkButtonStyle())
            .disabled(model.isWorking)
        }
        // The same way back as the system's bar would have given.
        .simultaneousGesture(DragGesture().onEnded { drag in
            if drag.startLocation.x < 24, drag.translation.width > 80 { model.back() }
        })
        .accessibilityAction(.escape) { model.back() }
    }

    private var zone: Text {
        Text("Time zone: \(Text(ZoneName.city(model.timeZone)).bold())")
    }

    private var change: some View {
        Button(action: changeZone) {
            Text("Change")
                .underline()
                .themeFont(.button)
                .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Change time zone")
        .disabled(model.isWorking || model.isStarted)
    }
}

/// One of the five places to listen.
private struct AppRow: View {
    let app: PodcastApp
    let isChosen: Bool
    let pick: () -> Void
    @Environment(\.accessibilityDifferentiateWithoutColor) private var withoutColor

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 12)
        Button(action: pick) {
            HStack(spacing: 12) {
                if isChosen && withoutColor { Image(systemName: "checkmark").accessibilityHidden(true) }
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 12) {
                        name.lineLimit(1)
                        Spacer(minLength: 0)
                        if let note = app.note { Text(note).themeFont(.time).lineLimit(1) }
                    }
                    VStack(alignment: .leading, spacing: 2) {
                        name.fixedSize(horizontal: false, vertical: true)
                        if let note = app.note {
                            Text(note).themeFont(.time).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            .multilineTextAlignment(.leading)
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .frame(maxWidth: .infinity, minHeight: 66)
            .foregroundStyle(isChosen ? Theme.color(.onSection) : Theme.text)
            .background(isChosen ? Theme.section("tech") : Theme.background, in: shape)
            .overlay(shape.strokeBorder(isChosen ? Theme.text : Theme.color(.control), lineWidth: 2))
            .contentShape(shape)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(app.note.map { "\(app.name), \($0)" } ?? app.name)
        .accessibilityAddTraits(isChosen ? [.isButton, .isSelected] : .isButton)
        .accessibilityAction(.default, pick)
    }

    private var name: some View { Text(app.name).themeFont(.button) }
}

/// Settings' list of zones, choosing only: nothing is sent.
private struct SignUpZoneView: View {
    let model: OnboardingModel
    @State private var query = ""
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        MixPage(back: "Back") {
            VStack(alignment: .leading, spacing: 12) {
                ScreenHeading(text: "Time zone")
                BoxedField(label: "Search time zones", prompt: "Search", text: $query, singleLine: true)
                    .autocorrectionDisabled()
            }
            .padding(.bottom, 8)
            ZoneList(saved: model.timeZone, query: query) { zone in
                model.timeZone = zone
                dismiss()
            }
        }
    }
}

/// The private link, shown once. There is no way back: the episode is started.
private struct ConnectStep: View {
    let model: OnboardingModel
    @Environment(\.openURL) private var openURL

    private var heading: String {
        guard model.feedURL != nil else { return "Other podcast apps aren't available right now" }
        return "Add Earbrief to \(model.app == .another ? "your app" : model.app.name)"
    }

    var body: some View {
        StepPage(message: model.message) {
            StepHeading(text: heading)
            if let link = model.feedURL {
                Text(
                    "You're set up. Add your private link now: it is shown only this once. "
                        + "You can make a new one in Settings."
                )
                .fixedSize(horizontal: false, vertical: true)
                buttons
                Text(link)
                    .themeFont(.footnote)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                Text("Anyone who has it can hear your episodes, so don't share it.")
                    .foregroundStyle(Theme.muted)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                Text("You're set up. Listen in the Today tab.")
                    .fixedSize(horizontal: false, vertical: true)
            }
        } footer: {
            Button {
                Task { await model.finish() }
            } label: {
                HStack(spacing: 8) {
                    if model.isWorking { ProgressView().tint(Theme.onPlayer) }
                    Text("Go to my episode")
                }
            }
            .buttonStyle(InkButtonStyle())
            .disabled(model.isWorking)
        }
    }

    @ViewBuilder private var buttons: some View {
        if model.app == .another {
            Text("Your link is copied. Paste it where your app adds a show by its address.")
                .fixedSize(horizontal: false, vertical: true)
            Button("Copy link again") { model.copyLink() }
                .buttonStyle(OutlinedButtonStyle())
        } else {
            if let url = model.appURL {
                Button("Open \(model.app.name)") {
                    openURL(url) { accepted in
                        if !accepted { model.openFailed() }
                    }
                }
                .buttonStyle(PrimaryButtonStyle())
            }
            Button("Copy link") { model.copyLink() }
                .buttonStyle(OutlinedButtonStyle())
        }
    }
}
