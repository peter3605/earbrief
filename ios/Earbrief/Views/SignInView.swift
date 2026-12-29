import AuthenticationServices
import SwiftUI

struct SignInView: View {
    let auth: AuthModel
    @State private var email = ""
    @State private var pasted = ""
    @State private var rawNonce = ""

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    SignInWithAppleButton(.signIn) { request in
                        rawNonce = AppleSignIn.configure(request)
                    } onCompletion: { result in
                        handleApple(result)
                    }
                    .frame(height: 44)
                }
                Section("Email me a link") {
                    TextField("Email", text: $email)
                        .textContentType(.emailAddress)
                        .keyboardType(.emailAddress)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    Button("Email me a link") { Task { await auth.sendLink(email: email) } }
                        .disabled(email.isEmpty || auth.isWorking)
                    if auth.linkRequested {
                        Text("If that address has an invite, a link is on its way.")
                            .themeFont(.footnote)
                    }
                }
                Section("Paste the link from your email") {
                    TextField("Link", text: $pasted)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    Button("Sign in") { Task { await auth.signIn(pastedLink: pasted) } }
                        .disabled(pasted.isEmpty || auth.isWorking)
                }
                if let message = auth.message {
                    Section { Text(message).foregroundStyle(Theme.danger) }
                }
            }
            .themedScreen()
            .navigationTitle("Earbrief")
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
        Task { await auth.signInWithApple(identityToken: token, nonce: nonce) }
    }
}
