// Settings (EAR-B52, docs/specs/ios-app.md): how to listen, and the account.
import SwiftUI

struct SettingsView: View {
    let auth: AuthModel
    let importing: ImportModel
    @State private var confirmingDelete = false
    @State private var typed = ""
    @Environment(\.openURL) private var openURL

    var body: some View {
        MixPage(back: "Your mix") {
            ScreenHeading(text: "Settings").padding(.bottom, 16)
            if case .signedIn(let me) = auth.state {
                listening(me)
                account(me)
            }
        }
        .navigationTitle("Settings")
        .onAppear { auth.clearMessage() }
        .onChange(of: auth.message) { _, message in
            if let message { Announcer.post(message) }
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

    @ViewBuilder private func listening(_ me: Me) -> some View {
        heading("Listening")
        link(.anotherApp, "Podcast app")
        link(.timeZone, "Time zone", value: me.listener.map { ZoneName.city($0.timeZone) })
        link(.importShows, "Import podcasts you follow", value: importing.isWorking ? "Importing" : nil, rule: false)
    }

    @ViewBuilder private func account(_ me: Me) -> some View {
        heading("Account").padding(.top, 20)
        SettingRow(title: "Email", value: me.email, leads: false)
        Hairline()
        if me.appleLinked {
            SettingRow(title: "Sign in with Apple", value: "Linked", leads: false)
            Hairline()
        } else {
            link(.apple, "Sign in with Apple", value: "Not linked")
        }
        Menu {
            Button("Privacy") { open("privacy") }
            Button("Terms") { open("terms") }
        } label: {
            SettingRow(title: "Privacy and terms")
        }
        .buttonStyle(.plain)
        Button("Sign out") { Task { await auth.signOut() } }
            .buttonStyle(OutlinedButtonStyle())
            .disabled(auth.isWorking)
            .padding(.top, 20)
        Button {
            typed = ""
            confirmingDelete = true
        } label: {
            Text("Delete account")
                .themeFont(.button)
                .foregroundStyle(Theme.danger)
                .frame(maxWidth: .infinity, minHeight: Theme.buttonHeight)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(auth.isWorking)
        .padding(.top, 8)
        if let message = auth.message { WarningLine(text: message) }
    }

    private func heading(_ text: String) -> some View {
        Text(text).themeFont(.heading)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
    }

    @ViewBuilder
    private func link(_ route: MixRoute, _ title: String, value: String? = nil, rule: Bool = true) -> some View {
        NavigationLink(value: route) { SettingRow(title: title, value: value) }
            .buttonStyle(.plain)
        if rule { Hairline() }
    }

    private func open(_ page: String) {
        openURL(EarbriefApp.baseURL.appendingPathComponent(page))
    }
}
