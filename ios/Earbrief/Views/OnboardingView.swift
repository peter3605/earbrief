import SwiftUI
import UniformTypeIdentifiers

struct OnboardingView: View {
    let auth: AuthModel
    @State private var model: OnboardingModel

    init(auth: AuthModel, api: any EarbriefAPI) {
        self.auth = auth
        _model = State(initialValue: OnboardingModel(api: api, refresh: { await auth.refresh() }))
    }

    var body: some View {
        NavigationStack {
            switch model.step {
            case .topics: TopicsStep(model: model)
            case .about: AboutStep(model: model)
            case .subscribe: SubscribeStep(model: model)
            case .firstEpisode: FirstEpisodeView(model: model, api: model.api)
            }
        }
    }
}

private struct TopicsStep: View {
    let model: OnboardingModel

    var body: some View {
        Form {
            Section("What should your daily briefing cover?") { TopicList(model: model.topics) }
            if let message = model.shownMessage { Section { Text(message).foregroundStyle(Theme.danger) } }
            Section {
                Button("Next") { Task { await model.nextFromTopics() } }
                    .disabled(!model.topics.canSave)
            }
        }
        .themedScreen()
        .navigationTitle("Topics")
        .task { await model.loadTopics() }
    }
}

private struct AboutStep: View {
    @Bindable var model: OnboardingModel
    @State private var picking = false

    private var types: [UTType] {
        if let opml = UTType("public.opml") { return [.xml, opml] }
        return [.xml, .data]
    }

    var body: some View {
        Form {
            Section("What do you want to hear about?") {
                TextField("For example, football tactics", text: $model.want, axis: .vertical)
            }
            Section("Anything you don't want?") {
                TextField("For example, celebrity gossip", text: $model.dontWant, axis: .vertical)
            }
            Section("Your podcasts (optional)") {
                Button(model.opmlName ?? "Choose an OPML file") { picking = true }
                if model.opmlText != nil { Button("Remove file") { model.clearOPML() } }
            }
            Section("Time zone") {
                Picker("Time zone", selection: $model.timeZone) {
                    ForEach(model.zones, id: \.self) { Text($0).tag($0) }
                }
            }
            if let message = model.shownMessage { Section { Text(message).foregroundStyle(Theme.danger) } }
            Section {
                Button("Next") { Task { await model.nextFromAbout() } }.disabled(model.isWorking)
            }
        }
        .themedScreen()
        .navigationTitle("About you")
        .fileImporter(isPresented: $picking, allowedContentTypes: types) { result in
            guard case .success(let url) = result else { return }
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            model.useOPML(data: try? Data(contentsOf: url), name: url.lastPathComponent)
        }
    }
}

private struct SubscribeStep: View {
    let model: OnboardingModel

    var body: some View {
        Form {
            if let feed = model.feedURL {
                Section("Your private feed") {
                    Text(feed).themeFont(.footnote).textSelection(.enabled)
                    Button("Copy") { UIPasteboard.general.string = feed }
                    Text("This link is shown only now. You can make a new one in Settings.")
                        .themeFont(.footnote)
                }
                Section("Open in a podcast app") {
                    ForEach(SubscribeLinks.make(feedURL: feed), id: \.name) { link in
                        Link(link.name, destination: link.url)
                    }
                }
            } else {
                Section { Text("Your episodes will appear in the Today tab.") }
            }
            Section { Button("Done") { model.doneSubscribing() } }
        }
        .themedScreen()
        .navigationTitle("Listen")
    }
}

struct FirstEpisodeView: View {
    let model: OnboardingModel
    @State private var first: FirstEpisodeModel

    init(model: OnboardingModel, api: any EarbriefAPI) {
        self.model = model
        _first = State(initialValue: FirstEpisodeModel(api: api))
    }

    var body: some View {
        Form {
            Section {
                if let message = first.message { Text(message) } else if first.error == nil { ProgressView() }
                if let error = first.error { Text(error).foregroundStyle(Theme.danger) }
                if let message = model.message { Text(message).foregroundStyle(Theme.danger) }
            }
            Section { Button("Go to my episodes") { Task { await model.finish() } } }
        }
        .themedScreen()
        .navigationTitle("Your first episode")
        .task { await first.run() }
    }
}
