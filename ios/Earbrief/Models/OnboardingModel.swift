// Sign-up: the topics, then where to listen, then the private link for another app (decision 0042).
// The typed words and the private link are never logged, and the link lives only here (EI-8).
import Foundation
import Observation
import UIKit

/// Where the listener wants to hear the show.
enum PodcastApp: CaseIterable, Equatable {
    case inThisApp, applePodcasts, overcast, pocketCasts, another

    /// The last three words of each are also `SubscribeLinks`' names.
    var name: String {
        switch self {
        case .inThisApp: "In this app"
        case .applePodcasts: "Apple Podcasts"
        case .overcast: "Overcast"
        case .pocketCasts: "Pocket Casts"
        case .another: "Another app"
        }
    }

    var note: String? {
        switch self {
        case .inThisApp: "Learns fastest"
        case .another: "Copies your link"
        default: nil
        }
    }
}

@MainActor
@Observable
final class OnboardingModel {
    enum Step: Equatable { case topics, app, connect }

    static let maxText = 2000
    static let badTimeZone = "Pick your time zone from the list."
    static let tooLong = "That's too long. Shorten it and try again."
    static let copied = "Copied."

    private(set) var step: Step = .topics
    let topics: TopicsModel
    var want = ""
    var timeZone: String
    var app: PodcastApp = .inThisApp
    /// The private link, held only for an app that needs it. Null when the server serves none
    /// (EI-11).
    private(set) var feedURL: String?
    private(set) var message: String?
    private(set) var isWorking = false
    /// The episode is started but the app has not heard it from `me()`: only that is left to do.
    private(set) var isStarted = false

    private let api: any EarbriefAPI
    private let isLive: @MainActor () -> Bool
    private let announce: Announce
    private let copy: @MainActor (String) -> Void
    private let refresh: @MainActor () async -> String?

    init(
        api: any EarbriefAPI,
        timeZone: String = TimeZone.current.identifier,
        isLive: @escaping @MainActor () -> Bool = { true },
        announce: @escaping Announce = Announcer.post,
        copy: @escaping @MainActor (String) -> Void = { UIPasteboard.general.string = $0 },
        refresh: @escaping @MainActor () async -> String?
    ) {
        self.api = api
        self.topics = TopicsModel(api: api, isLive: isLive, announce: announce)
        // A name the server would refuse, such as `GMT`, is not offered.
        self.timeZone = ZoneName.all(with: nil).contains(timeZone) ? timeZone : "UTC"
        self.isLive = isLive
        self.announce = announce
        self.copy = copy
        self.refresh = refresh
    }

    // MARK: step 1

    /// In the order the server lists the topics.
    var chosenTopics: [Topic] { topics.topics.filter { topics.chosen.contains($0.key) } }

    var canContinue: Bool { !chosenTopics.isEmpty && !isWorking }

    var continueTitle: String {
        switch chosenTopics.count {
        case 0: "Pick at least one"
        case 1: "Continue with 1 topic"
        case let count: "Continue with \(count) topics"
        }
    }

    /// What is above the pinned button.
    var shownMessage: String? { message ?? (step == .topics ? topics.message : nil) }

    /// Asked once: a second read would put the server's ticks over the ones made here.
    func loadTopics() async {
        guard !topics.loaded else { return }
        await topics.load()
        if !topics.loaded, let error = topics.loadError, isLive() { announce(error) }
    }

    func toggle(_ key: String) {
        message = nil
        topics.clearMessage()
        topics.toggle(key)
    }

    func nextFromTopics() async {
        guard canContinue else { return }
        isWorking = true
        defer { isWorking = false }
        message = nil
        let saved = await topics.save()
        guard isLive() else { return }
        if saved {
            step = .app
        } else if let sentence = topics.message {
            announce(sentence)
        }
    }

    // MARK: step 2

    func back() {
        guard step == .app, !isWorking, !isStarted else { return }
        message = nil
        step = .topics
    }

    /// "Make my episode", or "Go to my episode" once it is started. A reply that lands after the
    /// login ended changes nothing (EI-4).
    func makeEpisode() async {
        guard !isWorking, step == .app else { return }
        isWorking = true
        defer { isWorking = false }
        message = nil
        if isStarted {
            await readMe()
            return
        }
        let choice = app
        do {
            let link = try await api.onboardingAbout(
                want: String(want.prefix(Self.maxText)), dontWant: "", opml: nil, timeZone: timeZone)
            guard isLive() else { return }
            if choice == .inThisApp {
                isStarted = true
                await readMe()
            } else {
                feedURL = link
                step = .connect
                if choice == .another, link != nil { copyLink() }
            }
        } catch {
            guard isLive() else { return }
            switch error as? APIError {
            case .conflict("already_started"):
                isStarted = true
                await readMe()
            case .conflict("topics_needed"):
                step = .topics
                fail(TopicsModel.noTopics)
            case .invalid("time_zone"):
                fail(Self.badTimeZone)
            case .invalid:
                step = .topics
                fail(Self.tooLong)
            default:
                fail(AuthModel.sentence(for: error))
            }
        }
    }

    // MARK: connect

    /// The link that opens the chosen app, for the three the app has a link for.
    var appURL: URL? {
        guard let feedURL else { return nil }
        return SubscribeLinks.make(feedURL: feedURL).first { $0.name == app.name }?.url
    }

    func copyLink() {
        guard let feedURL else { return }
        copy(feedURL)
        announce(Self.copied)
    }

    func openFailed() {
        fail("Couldn't open \(app.name). Copy the link and add it there yourself.")
    }

    /// "Go to my episode" on the last screen: `me()` now says the listener has started.
    func finish() async {
        guard !isWorking else { return }
        isWorking = true
        defer { isWorking = false }
        message = nil
        await readMe()
    }

    private func readMe() async {
        guard let sentence = await refresh(), isLive() else { return }
        fail(sentence)
    }

    private func fail(_ sentence: String) {
        message = sentence
        announce(sentence)
    }
}
