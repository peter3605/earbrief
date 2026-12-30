// The screens under Settings (EAR-B52): another podcast app, the time zone, the import of a
// podcast list and Sign in with Apple.
import AuthenticationServices
import SwiftUI

/// The private link for other podcast apps.
struct AnotherAppView: View {
    @State private var feed: FeedLinkModel

    init(api: any EarbriefAPI) { _feed = State(initialValue: FeedLinkModel(api: api)) }

    var body: some View {
        MixPage(back: "Settings", spacing: 16) {
            ScreenHeading(text: "Listen in another app")
            Text("Other apps use a private link. Anyone who has it can hear your episodes, so don't share it.")
                .themeFont(.body)
                .fixedSize(horizontal: false, vertical: true)
            Button("Make a new link") { feed.ask() }
                .buttonStyle(PrimaryButtonStyle())
                .disabled(feed.isWorking)
            if feed.isWorking { ProgressView().frame(maxWidth: .infinity) }
            if let message = feed.message { WarningLine(text: message) }
            if let url = feed.feedURL { link(url) }
        }
        .navigationTitle("Listen in another app")
        .alert("Make a new link?", isPresented: Binding(
            get: { feed.confirming }, set: { if !$0 { feed.cancel() } })) {
            Button("New link") { Task { await feed.confirm() } }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Your old link keeps working for 7 days.")
        }
    }

    @ViewBuilder private func link(_ url: String) -> some View {
        ForEach(feed.links, id: \.name) { app in
            Link(destination: app.url) { Text(app.name) }
                .buttonStyle(OutlinedButtonStyle())
        }
        Button("Copy link") { UIPasteboard.general.string = url }
            .buttonStyle(OutlinedButtonStyle())
        Text(url).themeFont(.footnote).textSelection(.enabled)
            .fixedSize(horizontal: false, vertical: true)
        Text("This link is shown only now.").themeFont(.footnote).foregroundStyle(Theme.faint)
    }
}

/// Every time zone, searched, with the saved one marked.
struct TimeZoneView: View {
    let auth: AuthModel
    @State private var model: TimeZoneModel
    @State private var query = ""
    @Environment(\.dismiss) private var dismiss

    init(auth: AuthModel, api: any EarbriefAPI) {
        self.auth = auth
        _model = State(
            initialValue: TimeZoneModel(
                api: api, isLive: auth.liveLogin(), apply: { auth.timeZoneSaved($0) }))
    }

    private var listener: ListenerInfo? {
        if case .signedIn(let me) = auth.state { return me.listener }
        return nil
    }

    var body: some View {
        let saved = listener?.timeZone
        MixPage(back: "Settings") {
            VStack(alignment: .leading, spacing: 12) {
                ScreenHeading(text: "Time zone")
                if let delivery = listener?.delivery {
                    Text(delivery).themeFont(.body).fixedSize(horizontal: false, vertical: true)
                }
                BoxedField(label: "Search time zones", prompt: "Search", text: $query, singleLine: true)
                    .autocorrectionDisabled()
                if model.isWorking { ProgressView().frame(maxWidth: .infinity) }
                if let message = model.message { WarningLine(text: message) }
            }
            .padding(.bottom, 8)
            ZoneList(saved: saved, query: query, isBusy: model.isWorking) { zone in
                Task { if await model.save(zone) { dismiss() } }
            }
        }
        .navigationTitle("Time zone")
    }
}

/// The zones that fit the search, the marked one first until there is a search. What a tap does is
/// the caller's: Settings saves it, sign-up only keeps it.
struct ZoneList: View {
    let saved: String?
    let query: String
    var isBusy = false
    let pick: (String) -> Void

    var body: some View {
        let rows = ZoneName.rows(saved: saved, query: query)
        LazyVStack(alignment: .leading, spacing: 0) {
            if let chosen = rows.first {
                row(chosen, isSaved: true)
                Hairline()
            }
            ForEach(rows.all, id: \.self) { zone in
                row(zone, isSaved: zone == saved)
                Hairline()
            }
        }
    }

    private func row(_ zone: String, isSaved: Bool) -> some View {
        Button {
            pick(zone)
        } label: {
            HStack(spacing: 10) {
                Text(ZoneName.full(zone)).themeFont(.body)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                if isSaved { Image(systemName: "checkmark").accessibilityHidden(true) }
            }
            .padding(.vertical, 8)
            .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(isBusy)
        .accessibilityAddTraits(isSaved ? .isSelected : [])
    }
}

/// Reading the shows out of a podcast app's export.
struct ImportView: View {
    let model: ImportModel
    @State private var picking = false

    var body: some View {
        MixPage(back: "Settings", spacing: 16) {
            ScreenHeading(text: "Import podcasts you follow")
            Text(
                "Import the list your podcast app exports (an OPML file). "
                    + "We use the show names and descriptions to shape your mix."
            )
            .themeFont(.body)
            .fixedSize(horizontal: false, vertical: true)
            Button("Choose a file") { picking = true }
                .buttonStyle(PrimaryButtonStyle())
                .disabled(model.isWorking)
            if model.isWorking {
                ProgressView("Importing").frame(maxWidth: .infinity)
            }
            if let message = model.message {
                Text(message).themeFont(.body).fixedSize(horizontal: false, vertical: true)
            }
        }
        .navigationTitle("Import podcasts")
        .fileImporter(isPresented: $picking, allowedContentTypes: OPMLFile.types) { result in
            guard case .success(let url) = result else { return }
            let data = OPMLFile.read(url)
            Task { await model.use(data) }
        }
        .onDisappear { model.leave() }
    }
}

struct AppleLinkView: View {
    let auth: AuthModel
    @Environment(\.colorScheme) private var colorScheme
    @State private var rawNonce = ""
    @Environment(\.dismiss) private var dismiss

    private var isLinked: Bool {
        if case .signedIn(let me) = auth.state { return me.appleLinked }
        return false
    }

    var body: some View {
        MixPage(back: "Settings", spacing: 16) {
            ScreenHeading(text: "Sign in with Apple")
            Text("Link your Apple ID to sign in without waiting for an email.")
                .themeFont(.body)
                .fixedSize(horizontal: false, vertical: true)
            SignInWithAppleButton(.continue) { request in
                rawNonce = AppleSignIn.configure(request)
            } onCompletion: { result in
                handleApple(result)
            }
            .signInWithAppleButtonStyle(Theme.appleButtonStyle(colorScheme))
            // The system's button keeps the style it was made with.
            .id(colorScheme)
            .frame(height: Theme.buttonHeight)
            .disabled(auth.isWorking)
            if let message = auth.message { WarningLine(text: message) }
        }
        .navigationTitle("Sign in with Apple")
        .onAppear { auth.clearMessage() }
        .onChange(of: auth.message) { _, message in
            if let message { Announcer.post(message) }
        }
        .onChange(of: isLinked) { _, linked in
            if linked { dismiss() }
        }
    }

    private func handleApple(_ result: Result<ASAuthorization, Error>) {
        if case .failure(let error) = result, AppleSignIn.isCancel(error) { return }
        guard case .success(let authorization) = result,
              let token = AppleSignIn.identityToken(from: authorization)
        else {
            auth.appleFailed()
            return
        }
        let nonce = rawNonce
        Task { await auth.linkApple(identityToken: token, nonce: nonce) }
    }
}
