// "New feed link" in Settings: confirm, then show the URL once. The URL is never logged (EI-8).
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

    init(api: any EarbriefAPI) { self.api = api }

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
            message = "This server doesn't serve a feed. Listen in the Episodes tab."
        } catch {
            message = AuthModel.sentence(for: error)
        }
    }
}
