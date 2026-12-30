// The time zone and the import of a podcast list, both reached from Settings. No file, show name
// or reply is logged (EI-8).
import Foundation
import Observation

/// The words for a time zone.
enum ZoneName {
    /// "America/New_York" is "New York".
    static func city(_ identifier: String) -> String {
        let last = identifier.split(separator: "/").last.map(String.init) ?? identifier
        return last.replacingOccurrences(of: "_", with: " ")
    }

    /// The whole identifier as words to read and search.
    static func full(_ identifier: String) -> String {
        identifier.replacingOccurrences(of: "_", with: " ")
    }

    /// The server's rule (`listeners.py`, `_zone_names`): `Area/City`, not the legacy aliases.
    /// The phone also lists names such as `GMT`, which the server refuses.
    private static func serverTakes(_ identifier: String) -> Bool {
        identifier.wholeMatch(of: #/[A-Z][A-Za-z_]+(/[A-Za-z0-9_+\-]+)+/#) != nil
            && !identifier.hasPrefix("Etc/") && !identifier.hasPrefix("US/")
    }

    /// `UTC`, every zone of the phone's that the server takes, and the saved one if it is not
    /// among them.
    static func all(with saved: String?) -> [String] {
        var all = TimeZone.knownTimeZoneIdentifiers.filter(serverTakes)
        if !all.contains("UTC") { all.append("UTC") }
        if let saved, !all.contains(saved) { all.append(saved) }
        return all.sorted()
    }

    /// What the list shows: before any search, the saved zone first so it is in sight, then every
    /// zone (the saved one in its place too). A search shows only what it finds.
    static func rows(saved: String?, query: String) -> (first: String?, all: [String]) {
        let searching = !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        return (searching ? nil : saved, search(all(with: saved), for: query))
    }

    static func search(_ zones: [String], for query: String) -> [String] {
        let wanted = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !wanted.isEmpty else { return zones }
        return zones.filter { full($0).localizedCaseInsensitiveContains(wanted) }
    }
}

@MainActor
@Observable
final class TimeZoneModel {
    private(set) var message: String?
    private(set) var isWorking = false

    private let api: any EarbriefAPI
    private let isLive: @MainActor () -> Bool
    private let apply: @MainActor (TimeZoneReply) -> Void
    private let announce: Announce

    init(
        api: any EarbriefAPI, isLive: @escaping @MainActor () -> Bool = { true },
        apply: @escaping @MainActor (TimeZoneReply) -> Void,
        announce: @escaping Announce = Announcer.post
    ) {
        self.api = api
        self.isLive = isLive
        self.apply = apply
        self.announce = announce
    }

    /// True once the server has the zone and it is applied. A reply that lands after the login
    /// ended does nothing (EI-4).
    func save(_ identifier: String) async -> Bool {
        guard !isWorking else { return false }
        isWorking = true
        defer { isWorking = false }
        message = nil
        do {
            let reply = try await api.setTimeZone(identifier)
            guard isLive() else { return false }
            apply(reply)
            return true
        } catch {
            guard isLive() else { return false }
            message = AuthModel.sentence(for: error)
            announce(AuthModel.sentence(for: error))
            return false
        }
    }
}

@MainActor
@Observable
final class ImportModel {
    static let added = "Imported. Your next episode takes them into account."
    static let nothingNew = "There was nothing new to add from that list."
    static let badFile = "That file isn't a podcast list we can read. Nothing was saved."
    static let noShows = "We found no podcasts in that file. Nothing was saved."
    static let unavailable = "We couldn't read that right now. Nothing was saved. Try again later."

    private(set) var message: String?
    private(set) var isWorking = false

    private let api: any EarbriefAPI
    private let isLive: @MainActor () -> Bool
    private let announce: Announce

    init(
        api: any EarbriefAPI, isLive: @escaping @MainActor () -> Bool = { true },
        announce: @escaping Announce = Announcer.post
    ) {
        self.api = api
        self.isLive = isLive
        self.announce = announce
    }

    /// The bytes of the picked file, nil if it could not be read.
    func use(_ data: Data?) async {
        guard !isWorking else { return }
        guard let opml = OPMLFile.text(from: data) else {
            show(Self.badFile)
            return
        }
        isWorking = true
        defer { isWorking = false }
        message = nil
        let sentence: String
        do {
            sentence = try await api.importShows(opml: opml) > 0 ? Self.added : Self.nothingNew
        } catch APIError.invalid("opml") {
            sentence = Self.badFile
        } catch APIError.invalid("no_shows") {
            sentence = Self.noShows
        } catch APIError.server(503) {
            sentence = Self.unavailable
        } catch {
            sentence = AuthModel.sentence(for: error)
        }
        // A reply for a login that has ended says nothing (EI-4).
        if isLive() { show(sentence) }
    }

    /// On leaving the screen: an outcome that has been seen goes.
    func leave() {
        if !isWorking { message = nil }
    }

    private func show(_ sentence: String) {
        message = sentence
        announce(sentence)
    }
}
