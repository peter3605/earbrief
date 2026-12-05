// Onboarding's last step: shows the server's message and polls while an episode is being built.
import Foundation
import Observation

@MainActor
@Observable
final class FirstEpisodeModel {
    static let interval: Duration = .seconds(10)
    static let limit: TimeInterval = 15 * 60

    private(set) var state: String?
    private(set) var message: String?
    private(set) var error: String?

    private let api: any EarbriefAPI
    private let sleep: @MainActor (Duration) async throws -> Void
    private let now: @MainActor () -> Date

    init(
        api: any EarbriefAPI,
        sleep: @escaping @MainActor (Duration) async throws -> Void = { try await Task.sleep(for: $0) },
        now: @escaping @MainActor () -> Date = { Date() }
    ) {
        self.api = api
        self.sleep = sleep
        self.now = now
    }

    /// Run from the view's `.task`: SwiftUI cancels it when the screen goes away.
    func run() async {
        let start = now()
        while !Task.isCancelled {
            do {
                let reply = try await api.firstEpisode()
                state = reply.state
                message = reply.message
                error = nil
                guard reply.state == "queued" || reply.state == "running" else { return }
            } catch {
                self.error = AuthModel.sentence(for: error)
                // Only a dropped connection is worth another try, on the next tick.
                guard case APIError.transport = error else { return }
            }
            do { try await sleep(Self.interval) } catch { return }
            if Task.isCancelled || now().timeIntervalSince(start) > Self.limit { return }
        }
    }
}
