// The checks the app makes on a picked podcast list before sending it, used by sign-up and by the
// import in Settings. Nothing here logs the file or its name (EI-8).
import Foundation
import UniformTypeIdentifiers

enum OPMLFile {
    static let maxBytes = 1_000_000

    static var types: [UTType] {
        if let opml = UTType("public.opml") { return [.xml, opml] }
        return [.xml, .data]
    }

    /// The file's text, or nil for a file the app refuses: unread, too big or not UTF-8.
    static func text(from data: Data?) -> String? {
        guard let data, data.count <= maxBytes else { return nil }
        return String(data: data, encoding: .utf8)
    }

    /// The bytes of a file the picker handed over.
    static func read(_ url: URL) -> Data? {
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        return try? Data(contentsOf: url)
    }
}
