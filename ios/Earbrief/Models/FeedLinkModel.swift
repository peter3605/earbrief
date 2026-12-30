// "Make a new link" for another podcast app: confirm, then show the URL once. The URL is never
// logged (EI-8).
import Foundation
import Observation

@MainActor
@Observable
final class FeedLinkModel {
    private(set) var confirming = false
    private(set) var feedURL: String?
    private(set) var message: String?
    private(set) var isWorking = false

    private let api: any EarbriefAPI
    private let announce: Announce

    init(api: any EarbriefAPI, announce: @escaping Announce = Announcer.post) {
        self.api = api
        self.announce = announce
    }

    var links: [(name: String, url: URL)] { feedURL.map { SubscribeLinks.make(feedURL: $0) } ?? [] }

    func ask() { confirming = true }
    func cancel() { confirming = false }
    func dismissLink() { feedURL = nil }

    func confirm() async {
        confirming = false
        isWorking = true
        message = nil
        defer { isWorking = false }
        do {
            feedURL = try await api.newFeedLink()
        } catch APIError.notFound {
            show("Other podcast apps aren't available right now. Listen in the Today tab.")
        } catch {
            show(AuthModel.sentence(for: error))
        }
    }

    private func show(_ sentence: String) {
        message = sentence
        announce(sentence)
    }
}
