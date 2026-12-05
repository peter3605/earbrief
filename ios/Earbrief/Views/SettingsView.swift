import AuthenticationServices
import SwiftUI

struct SettingsView: View {
    let auth: AuthModel
    let me: Me
    @State private var confirmingDelete = false
    @State private var typed = ""
    @State private var rawNonce = ""

    var body: some View {
        Form {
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
            Section {
                Button("Sign out") { Task { await auth.signOut() } }
                Button("Delete account", role: .destructive) {
                    typed = ""
                    confirmingDelete = true
                }
            }
            if let message = auth.message {
                Section { Text(message).foregroundStyle(.red) }
            }
        }
        .navigationTitle("Settings")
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
