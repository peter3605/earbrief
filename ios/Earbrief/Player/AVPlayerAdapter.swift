// The real audio engine, lock-screen info and lock-screen buttons. Thin on purpose: every rule is
// in PlayerModel and tested there. It cannot be exercised by the unit tests; the on-device checks
// are in docs/checklists/after-merge.md. It never logs the URL it plays (EI-8).
import AVFoundation
import Foundation
import MediaPlayer

@MainActor
final class AVPlayerAdapter: AudioPlayer {
    var onTime: ((Double) -> Void)?
    var onEnded: (() -> Void)?
    var onFailed: (() -> Void)?
    var onSystemPause: ((_ resumable: Bool) -> Void)?
    var onSystemResume: (() -> Void)?

    private var player: AVPlayer?
    private var timeObserver: Any?
    private var statusObservation: NSKeyValueObservation?
    private var observers: [NSObjectProtocol] = []
    private var rate: Float = 1
    private var wantsToPlay = false
    /// Time updates are dropped from a seek until the latest one has finished.
    private var seekGeneration = 0
    private var seeking = false

    init() {}

    func load(_ url: URL) {
        stop()
        let session = AVAudioSession.sharedInstance()
        try? session.setCategory(.playback, mode: .spokenAudio)
        try? session.setActive(true)

        let item = AVPlayerItem(url: url)
        let player = AVPlayer(playerItem: item)
        player.automaticallyWaitsToMinimizeStalling = true
        self.player = player

        timeObserver = player.addPeriodicTimeObserver(
            forInterval: CMTime(seconds: 0.5, preferredTimescale: 600), queue: .main
        ) { [weak self] time in
            let seconds = time.seconds
            MainActor.assumeIsolated {
                if seconds.isFinite, self?.seeking == false { self?.onTime?(seconds) }
            }
        }
        statusObservation = item.observe(\.status, options: [.new]) { [weak self] item, _ in
            if item.status == .failed {
                Task { @MainActor in self?.onFailed?() }
            }
        }
        let center = NotificationCenter.default
        observers.append(
            center.addObserver(
                forName: AVPlayerItem.didPlayToEndTimeNotification, object: item, queue: .main
            ) { [weak self] _ in
                MainActor.assumeIsolated { self?.onEnded?() }
            })
        observers.append(
            center.addObserver(
                forName: AVPlayerItem.failedToPlayToEndTimeNotification, object: item, queue: .main
            ) { [weak self] _ in
                MainActor.assumeIsolated { self?.onFailed?() }
            })
        observers.append(
            center.addObserver(
                forName: AVAudioSession.interruptionNotification, object: nil, queue: .main
            ) { [weak self] note in
                let raw = note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt
                let options = note.userInfo?[AVAudioSessionInterruptionOptionKey] as? UInt ?? 0
                MainActor.assumeIsolated {
                    guard let raw, let type = AVAudioSession.InterruptionType(rawValue: raw) else { return }
                    if type == .began {
                        self?.onSystemPause?(true)
                    } else {
                        if AVAudioSession.InterruptionOptions(rawValue: options).contains(.shouldResume) {
                            self?.onSystemResume?()
                        }
                    }
                }
            })
        observers.append(
            center.addObserver(
                forName: AVAudioSession.routeChangeNotification, object: nil, queue: .main
            ) { [weak self] note in
                let raw = note.userInfo?[AVAudioSessionRouteChangeReasonKey] as? UInt
                MainActor.assumeIsolated {
                    if let raw,
                       AVAudioSession.RouteChangeReason(rawValue: raw) == .oldDeviceUnavailable {
                        self?.onSystemPause?(false)
                    }
                }
            })
    }

    func play() {
        wantsToPlay = true
        try? AVAudioSession.sharedInstance().setActive(true)
        player?.playImmediately(atRate: rate)
    }

    func pause() {
        wantsToPlay = false
        player?.pause()
        deactivateSession()
    }

    func seek(to seconds: Double) {
        seekGeneration += 1
        let generation = seekGeneration
        seeking = true
        player?.seek(
            to: CMTime(seconds: seconds, preferredTimescale: 600), toleranceBefore: .zero,
            toleranceAfter: .zero
        ) { [weak self] _ in
            Task { @MainActor [weak self] in
                if let self, self.seekGeneration == generation { self.seeking = false }
            }
        }
    }

    func setRate(_ value: Double) {
        rate = Float(value)
        if wantsToPlay { player?.rate = rate }
    }

    func stop() {
        if let timeObserver { player?.removeTimeObserver(timeObserver) }
        timeObserver = nil
        statusObservation = nil
        for observer in observers { NotificationCenter.default.removeObserver(observer) }
        observers = []
        player?.pause()
        player = nil
        wantsToPlay = false
        seeking = false
        deactivateSession()
    }

    /// Lets other apps' audio carry on.
    private func deactivateSession() {
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }
}

@MainActor
final class SystemNowPlaying: NowPlaying {
    func show(_ info: NowPlayingInfo) {
        MPNowPlayingInfoCenter.default().nowPlayingInfo = [
            MPMediaItemPropertyTitle: info.title,
            MPMediaItemPropertyArtist: info.chapter,
            MPNowPlayingInfoPropertyElapsedPlaybackTime: info.elapsed,
            MPMediaItemPropertyPlaybackDuration: info.duration,
            MPNowPlayingInfoPropertyPlaybackRate: info.rate,
            MPNowPlayingInfoPropertyDefaultPlaybackRate: 1.0,
        ]
    }

    func clear() { MPNowPlayingInfoCenter.default().nowPlayingInfo = nil }
}

@MainActor
final class SystemRemoteCommands: RemoteCommands {
    private var targets: [(MPRemoteCommand, Any)] = []

    func install(_ handler: @escaping (RemoteCommand) -> Void) {
        remove()
        let center = MPRemoteCommandCenter.shared()
        func add(_ command: MPRemoteCommand, _ map: @escaping @Sendable (MPRemoteCommandEvent) -> RemoteCommand?) {
            command.isEnabled = true
            let target = command.addTarget { event in
                guard let mapped = map(event) else { return .commandFailed }
                MainActor.assumeIsolated { handler(mapped) }
                return .success
            }
            targets.append((command, target))
        }
        add(center.playCommand) { _ in .play }
        add(center.pauseCommand) { _ in .pause }
        add(center.togglePlayPauseCommand) { _ in .toggle }
        center.skipBackwardCommand.preferredIntervals = [NSNumber(value: PlayerModel.backSeconds)]
        add(center.skipBackwardCommand) { _ in .skipBack }
        center.skipForwardCommand.preferredIntervals = [NSNumber(value: PlayerModel.forwardSeconds)]
        add(center.skipForwardCommand) { _ in .skipForward }
        add(center.nextTrackCommand) { _ in .nextChapter }
        add(center.previousTrackCommand) { _ in .previousChapter }
        add(center.changePlaybackPositionCommand) { event in
            (event as? MPChangePlaybackPositionCommandEvent).map { .seek($0.positionTime) }
        }
    }

    func remove() {
        for (command, target) in targets { command.removeTarget(target) }
        targets = []
    }
}
