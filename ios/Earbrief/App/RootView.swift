import SwiftUI

struct RootView: View {
    let auth: AuthModel

    var body: some View {
        switch auth.state {
        case .checking:
            VStack(spacing: 16) {
                if let error = auth.loadError {
                    Text(error).multilineTextAlignment(.center)
                    Button("Try again") { Task { await auth.start() } }
                } else {
                    ProgressView()
                }
            }
            .padding()
            .task { await auth.start() }
        case .signedOut:
            SignInView(auth: auth)
        case .signedIn(let me):
            signedIn(me)
        }
    }

    @ViewBuilder
    private func signedIn(_ me: Me) -> some View {
        if me.listener == nil {
            NavigationStack {
                VStack(spacing: 16) {
                    Text("This account has no listener yet.")
                    Button("Sign out") { Task { await auth.signOut() } }
                }
                .padding()
                .navigationTitle("Earbrief")
            }
        } else if me.listener?.started == false {
            // B27b replaces this with onboarding.
            NavigationStack {
                VStack(spacing: 16) {
                    Text("Finish setting up")
                        .font(.title2)
                    NavigationLink("Settings") { SettingsView(auth: auth, me: me) }
                }
                .padding()
                .navigationTitle("Earbrief")
            }
        } else {
            // B27b adds Episodes, Topics and Rules tabs.
            TabView {
                NavigationStack { SettingsView(auth: auth, me: me) }
                    .tabItem { Label("Settings", systemImage: "gearshape") }
            }
        }
    }
}
