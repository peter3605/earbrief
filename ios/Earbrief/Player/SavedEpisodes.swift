// The small copy of what was last loaded, so a launch and a downloaded episode work with no network
// (EAR-B50, decision 0039): who is signed in, the episode list, and the details of the newest and
// the downloaded episodes. The signed audio and chapters links are never written (EI-8). It goes
// when the login ends (EI-4). Nothing here logs.
import Foundation
import Observation

@MainActor
@Observable
final class SavedEpisodes {
    private struct Copy: Codable {
        var me: Me?
        var list: EpisodeList?
        var details: [EpisodeDetail] = []
    }

    private var copy = Copy()
    /// The file has yet to be read: what it holds is added to `copy` once it can be.
    @ObservationIgnored private var unread = false
    /// Moves on every `clear()`. A writer takes it before its request, so a reply that lands after
    /// the login ended writes nothing.
    private(set) var ticket = 0

    private let fileURL: URL?
    private let downloads: DownloadStore

    /// `fileURL` is nil to keep the copy in memory only.
    init(fileURL: URL?, downloads: DownloadStore) {
        self.fileURL = fileURL
        self.downloads = downloads
        unread = fileURL != nil
        reload()
    }

    /// Reads the file if that has not been done: at the start, again if it could not be read then.
    /// What was recorded meanwhile is added to what the file held.
    func reload() {
        guard unread, let fileURL else { return }
        switch StoredFile.read(fileURL) {
        case .unreadable:
            return
        case .absent:
            unread = false
        case .data(let data):
            unread = false
            // A file that does not decode counts as nothing saved.
            guard let stored = try? JSONDecoder().decode(Copy.self, from: data) else { return }
            let recorded = Set(copy.details.map(\.id))
            copy = Copy(
                me: copy.me ?? stored.me, list: copy.list ?? stored.list,
                details: stored.details.filter { !recorded.contains($0.id) } + copy.details)
        }
    }

    static func defaultFileURL() -> URL {
        ListenQueue.applicationSupport().appendingPathComponent("saved.json")
    }

    var me: Me? { copy.me }
    var list: EpisodeList? { copy.list }

    func detail(_ id: Int) -> EpisodeDetail? { copy.details.first { $0.id == id } }

    /// The audio file and the saved details are both there: it can be played with no network.
    func isOnPhone(_ id: Int) -> Bool { downloads.localURL(for: id) != nil && detail(id) != nil }

    func save(me: Me, ticket: Int) {
        guard ticket == self.ticket else { return }
        copy.me = me
        write()
    }

    func save(list: EpisodeList, ticket: Int) {
        guard ticket == self.ticket else { return }
        copy.list = list
        drop()
        write()
    }

    func save(detail: EpisodeDetail, ticket: Int) {
        guard ticket == self.ticket else { return }
        let unsigned = EpisodeDetail(
            id: detail.id, date: detail.date, title: detail.title,
            durationSeconds: detail.durationSeconds, audioURL: "", chaptersURL: "",
            segments: detail.segments)
        copy.details.removeAll { $0.id == detail.id }
        copy.details.append(unsigned)
        drop()
        write()
    }

    /// A download went: its details may no longer be needed.
    func prune() {
        drop()
        write()
    }

    func clear() {
        ticket += 1
        copy = Copy()
        unread = false
        if let fileURL { try? FileManager.default.removeItem(at: fileURL) }
    }

    /// Only the newest episode's details and those of downloaded episodes are kept.
    private func drop() {
        // Without the file there is no telling which is newest.
        guard !unread else { return }
        let newest = copy.list?.episodes.first?.id
        copy.details.removeAll { $0.id != newest && downloads.localURL(for: $0.id) == nil }
    }

    private func write() {
        if unread {
            reload()
            // Never over a file that cannot be read.
            guard !unread else { return }
            drop()
        }
        guard var url = fileURL, let data = try? JSONEncoder().encode(copy) else { return }
        do {
            try FileManager.default.createDirectory(
                at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
            try data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try url.setResourceValues(values)
        } catch {
            // Not saved: the app works as before, only not offline.
        }
    }
}
