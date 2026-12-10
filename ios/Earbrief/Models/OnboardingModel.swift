// The web's onboarding order: topics, your own words, subscribe, first episode. No typed text, OPML
// or feed URL is ever logged (EI-8).
import Foundation
import Observation

@MainActor
@Observable
final class OnboardingModel {
    enum Step: Equatable { case topics, about, subscribe, firstEpisode }

    static let maxText = 2000
    static let maxOPMLBytes = 1_000_000
    static let badFile = "That file can't be read. Export your podcasts as OPML and try again."

    private(set) var step: Step = .topics
    let topics: TopicsModel
    var want = ""
    var dontWant = ""
    var timeZone: String
    private(set) var opmlText: String?
    private(set) var opmlName: String?
    /// Null when the server serves no feed (EI-11).
    private(set) var feedURL: String?
    private(set) var message: String?
    private(set) var isWorking = false

    let api: any EarbriefAPI
    private let refresh: @MainActor () async -> String?

    init(
        api: any EarbriefAPI,
        timeZone: String = TimeZone.current.identifier,
        refresh: @escaping @MainActor () async -> String?
    ) {
        self.api = api
        self.topics = TopicsModel(api: api)
        self.timeZone = timeZone
        self.refresh = refresh
    }

    var shownMessage: String? { message ?? (step == .topics ? topics.message : nil) }

    var zones: [String] {
        var all = TimeZone.knownTimeZoneIdentifiers.sorted()
        if !all.contains(timeZone) { all.append(timeZone) }
        return all
    }

    func loadTopics() async { await topics.load() }

    func nextFromTopics() async {
        message = nil
        if await topics.save() { step = .about }
    }

    /// Reads the picked file; a file that is not UTF-8 text or is too big is refused here.
    func useOPML(data: Data?, name: String?) {
        guard let data, data.count <= Self.maxOPMLBytes,
              let text = String(data: data, encoding: .utf8)
        else {
            opmlText = nil
            opmlName = nil
            message = Self.badFile
            return
        }
        opmlText = text
        opmlName = name
        message = nil
    }

    func clearOPML() { opmlText = nil; opmlName = nil }

    func nextFromAbout() async {
        isWorking = true
        message = nil
        defer { isWorking = false }
        do {
            feedURL = try await api.onboardingAbout(
                want: String(want.prefix(Self.maxText)),
                dontWant: String(dontWant.prefix(Self.maxText)),
                opml: opmlText, timeZone: timeZone)
            step = .subscribe
        } catch APIError.conflict("already_started") {
            message = await refresh()
        } catch APIError.conflict("topics_needed") {
            step = .topics
            message = TopicsModel.noTopics
        } catch APIError.invalid("time_zone") {
            message = "Pick your time zone from the list."
        } catch APIError.invalid("opml") {
            message = Self.badFile
        } catch APIError.invalid {
            message = "That's too long. Shorten it and try again."
        } catch {
            message = AuthModel.sentence(for: error)
        }
    }

    func doneSubscribing() { step = .firstEpisode }

    /// "Go to my episodes": re-reads `me()`, which now says the listener has started.
    func finish() async { message = await refresh() }
}
