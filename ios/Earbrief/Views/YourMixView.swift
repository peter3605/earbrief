// The Your mix tab until EAR-B52 draws it: the way to topics, "In your own words" and Settings.
import SwiftUI

struct YourMixView: View {
    let auth: AuthModel
    let api: any EarbriefAPI
    let me: Me

    var body: some View {
        List {
            Group {
                NavigationLink("Topics") {
                    TopicsView(model: TopicsModel(api: api)).toolbar(.hidden, for: .tabBar)
                }
                NavigationLink("In your own words") {
                    RulesView(model: RulesModel(api: api)).toolbar(.hidden, for: .tabBar)
                }
                NavigationLink("Settings") {
                    SettingsView(auth: auth, api: api, me: me).toolbar(.hidden, for: .tabBar)
                }
            }
            .themeFont(.story)
            .themedRows()
        }
        .themedScreen()
        .navigationTitle("Your mix")
    }
}
