import AuthenticationServices
import SwiftUI

struct SettingsView: View {
    let auth: AuthModel
    let me: Me
    @State private var feed: FeedLinkModel
    @State private var confirmingDelete = false
    @State private var typed = ""
    @State private var rawNonce = ""

    init(auth: AuthModel, api: any EarbriefAPI, me: Me) {
        self.auth = auth
        self.me = me
        _feed = State(initialValue: FeedLinkModel(api: api))
    }

    var body: some View {
        Form {
            Group {
              Section("Signed in as") { Text(me.email) }
              if !me.appleLinked {
                  Section {
                      SignInWithAppleButton(.continue) { request in
                          rawNonce = AppleSignIn.configure(request)
                      } onCompletion: { result in
                          handleApple(result)
                      }
                      .frame(height: 44)
                  } header: {
                      Text("Link Sign in with Apple")
                  }
              }
              Section("Feed link") {
                  Button("New feed link") { feed.ask() }.disabled(feed.isWorking)
                  if let url = feed.feedURL {
                      Text(url).themeFont(.footnote).textSelection(.enabled)
                      Button("Copy") { UIPasteboard.general.string = url }
                      ForEach(feed.links, id: \.name) { link in Link(link.name, destination: link.url) }
                      Text("This link is shown only now.").themeFont(.footnote)
                  }
                  if let message = feed.message { Text(message).themeFont(.footnote) }
              }
              Section {
                  Button("Sign out") { Task { await auth.signOut() } }
                  Button("Delete account", role: .destructive) {
                      typed = ""
                      confirmingDelete = true
                  }
              }
              if let message = auth.message {
                  Section { Text(message).foregroundStyle(Theme.danger) }
              }
            }
            .themedRows()
        }
        .themedScreen()
        .navigationTitle("Settings")
        .alert("Make a new feed link?", isPresented: Binding(
            get: { feed.confirming }, set: { if !$0 { feed.cancel() } })) {
            Button("New link") { Task { await feed.confirm() } }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Your old link keeps working for 7 days.")
        }
        .alert("Delete account", isPresented: $confirmingDelete) {
            TextField("Type delete", text: $typed)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
            Button("Delete", role: .destructive) {
                if typed.trimmingCharacters(in: .whitespaces).lowercased() == "delete" {
                    Task { await auth.deleteAccount() }
                }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("This removes your account and your episodes. Type the word delete to confirm.")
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
