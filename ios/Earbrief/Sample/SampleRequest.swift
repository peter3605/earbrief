// Sample screens (EAR-B49, docs/specs/ios-app.md): `-sample <scenario> -screen <name>` launches the
// app on made-up data for scripts/ios-screens.sh. All of this folder is Debug only, and none of it
// touches the Keychain, the network or a stored file.
//
// A new scenario is a case of `SampleScenario` and its data in SampleData; a new screen is a case
// of `SampleScreen` here.
#if DEBUG
import Foundation

enum SampleScenario: String, CaseIterable {
    case ready, empty, making, offline, missed
    case offlineEmpty = "offline-empty"
    case missedEmpty = "missed-empty"
    case noSections = "no-sections"
    case weather
    case unsaved, linked
}

enum SampleScreen: String, CaseIterable {
    case today, earlier, mix, playing, mini, why, settings
    case timeZone = "time-zone"
    case anotherApp = "another-app"
    case importShows = "import"
    case apple
    case signIn = "sign-in"
    case signInLink = "sign-in-link"
    case noInvite = "no-invite"
    case pickTopics = "pick-topics"
    case pickApp = "pick-app"
    case connect
    case noListener = "no-listener"

    var tab: AppTab {
        switch self {
        case .today, .playing, .why: .today
        case .earlier: .earlier
        case .mix, .mini, .settings, .timeZone, .anotherApp, .importShows, .apple: .mix
        // Shown instead of the tabs.
        case .signIn, .signInLink, .noInvite, .pickTopics, .pickApp, .connect, .noListener: .today
        }
    }

    /// The screens with nobody signed in.
    var isSignedOut: Bool { self == .signIn || self == .signInLink || self == .noInvite }

    /// The screens of sign-up, for a listener who has not started.
    var isSignUp: Bool { self == .pickTopics || self == .pickApp || self == .connect }

    /// The screens pushed over Your mix to get to this one.
    var mixPath: [MixRoute] {
        switch self {
        case .settings: [.settings]
        case .timeZone: [.settings, .timeZone]
        case .anotherApp: [.settings, .anotherApp]
        case .importShows: [.settings, .importShows]
        case .apple: [.settings, .apple]
        default: []
        }
    }

    /// Whether the screen needs an episode playing.
    var plays: Bool { self == .playing || self == .mini || self == .why }
}

struct SampleRequest: Equatable {
    let scenario: SampleScenario
    let screen: SampleScreen

    struct Invalid: Error, Equatable {
        let message: String
    }

    /// Nil without `-sample`. `-screen` defaults to Today.
    static func parse(_ arguments: [String]) throws -> SampleRequest? {
        func value(after flag: String) -> String? {
            guard let index = arguments.firstIndex(of: flag) else { return nil }
            return index + 1 < arguments.count ? arguments[index + 1] : ""
        }
        guard let name = value(after: "-sample") else { return nil }
        guard let scenario = SampleScenario(rawValue: name) else {
            throw Invalid(message: "Unknown sample scenario '\(name)'. Known: \(names(SampleScenario.self)).")
        }
        let screenName = value(after: "-screen") ?? SampleScreen.today.rawValue
        guard let screen = SampleScreen(rawValue: screenName) else {
            throw Invalid(message: "Unknown sample screen '\(screenName)'. Known: \(names(SampleScreen.self)).")
        }
        let data = SampleData(scenario: scenario)
        guard !screen.plays || (!data.episodes.isEmpty && !data.isOffline) else {
            throw Invalid(message: "Sample screen '\(screenName)' needs an episode; '\(name)' has none.")
        }
        return SampleRequest(scenario: scenario, screen: screen)
    }

    private static func names<T: CaseIterable & RawRepresentable>(_: T.Type) -> String
    where T.RawValue == String {
        T.allCases.map(\.rawValue).joined(separator: ", ")
    }
}
#endif
