import SwiftUI

/// Signed in, with no podcast behind the account.
struct NoListenerView: View {
    let auth: AuthModel
    @State private var isChecking = false

    private var email: String {
        if case .signedIn(let me) = auth.state { return me.email }
        return ""
    }

    var body: some View {
        MixPage(spacing: 16) {
            ScreenHeading(text: "This account isn't set up yet")
            Text(
                "You're signed in as \(email), but there is no podcast for this account. "
                    + "Ask the person who invited you."
            )
            .fixedSize(horizontal: false, vertical: true)
            if let message = auth.message { WarningLine(text: message) }
            Button {
                Task {
                    isChecking = true
                    auth.clearMessage()
                    if let sentence = await auth.refresh() { Announcer.post(sentence) }
                    isChecking = false
                }
            } label: {
                HStack(spacing: 8) {
                    if isChecking { ProgressView() }
                    Text("Check again")
                }
            }
            .buttonStyle(PrimaryButtonStyle())
            .disabled(isChecking || auth.isWorking)
            Button("Sign out") { Task { await auth.signOut() } }
                .buttonStyle(OutlinedButtonStyle())
                .disabled(isChecking || auth.isWorking)
        }
        .themeFont(.body)
        .onAppear { auth.clearMessage() }
    }
}
