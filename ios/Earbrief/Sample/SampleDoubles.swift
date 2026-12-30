// The player's seams for the sample screens: no sound, no lock screen, no network.
#if DEBUG
import Foundation

/// Plays nothing. Its clock moves only while playing.
final class SilentAudioPlayer: AudioPlayer {
    var onTime: ((Double) -> Void)?
    var onEnded: (() -> Void)?
    var onFailed: (() -> Void)?
    var onSystemPause: ((_ resumable: Bool) -> Void)?
    var onSystemResume: (() -> Void)?

    private(set) var position = 0.0
    private var duration = 0.0
    private var rate = 1.0
    private var clock: Task<Void, Never>?
    private static let tick = 0.5

    func load(_ url: URL) {
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems
        // A downloaded sample file has no query: let it seek anywhere.
        duration =
            items?.first { $0.name == "seconds" }?.value.flatMap(Double.init) ?? (url.isFileURL ? .infinity : 0)
        position = 0
    }

    func play() {
        guard clock == nil else { return }
        clock = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(Self.tick))
                if Task.isCancelled { return }
                self?.advance()
            }
        }
    }

    func pause() {
        clock?.cancel()
        clock = nil
    }

    func seek(to seconds: Double) {
        position = min(max(seconds, 0), duration)
        onTime?(position)
    }

    func setRate(_ rate: Double) { self.rate = rate }
    func stop() { pause() }

    private func advance() {
        position = min(position + Self.tick * rate, duration)
        onTime?(position)
        if position >= duration {
            pause()
            onEnded?()
        }
    }
}

final class SilentNowPlaying: NowPlaying {
    func show(_ info: NowPlayingInfo) {}
    func clear() {}
}

final class SilentRemoteCommands: RemoteCommands {
    func install(_ handler: @escaping (RemoteCommand) -> Void) {}
    func remove() {}
}

/// The phone with no network.
struct NoNetwork: Reachability {
    var isReachable: Bool { false }
    func start(_ onReachable: @escaping @Sendable () -> Void) {}
}

/// Fails every request, so a download from a sample screen goes nowhere.
final class NoNetworkProtocol: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        client?.urlProtocol(self, didFailWithError: URLError(.notConnectedToInternet))
    }
    override func stopLoading() {}
}
#endif
