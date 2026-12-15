// The three seams between PlayerModel and the system, so the model is tested without playing any
// audio: the audio engine, the lock-screen info and the lock-screen buttons.
import Foundation

/// The audio engine. `AVPlayerAdapter` is the real one. The callbacks run on the main actor.
@MainActor
protocol AudioPlayer: AnyObject {
    /// Called about twice a second while playing, with the playhead in seconds.
    var onTime: ((Double) -> Void)? { get set }
    /// The item played to its end.
    var onEnded: (() -> Void)? { get set }
    /// The item could not be loaded, or the stream failed part way.
    var onFailed: (() -> Void)? { get set }
    /// The system took the audio away: an interruption began, or the headphones were unplugged.
    /// `resumable` is false for a route change, which the system never resumes.
    var onSystemPause: ((_ resumable: Bool) -> Void)? { get set }

    /// An interruption ended and the system says playback should resume.
    var onSystemResume: (() -> Void)? { get set }

    func load(_ url: URL)
    func play()
    func pause()
    func seek(to seconds: Double)
    func setRate(_ rate: Double)
    /// Stops and releases the item (the player screen closed).
    func stop()
}

struct NowPlayingInfo: Equatable {
    let title: String
    /// The chapter's title, shown as the artist line.
    let chapter: String
    let elapsed: Double
    let duration: Double
    /// 0 when paused.
    let rate: Double
}

@MainActor
protocol NowPlaying: AnyObject {
    func show(_ info: NowPlayingInfo)
    func clear()
}

enum RemoteCommand: Equatable {
    case play, pause, toggle
    case skipBack, skipForward
    case nextChapter, previousChapter
    case seek(Double)
}

@MainActor
protocol RemoteCommands: AnyObject {
    func install(_ handler: @escaping (RemoteCommand) -> Void)
    func remove()
}
