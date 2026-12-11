// What the sources-and-why sheet shows, with the web block's words (docs/specs/segment-why.md).
// Pure: the app writes no reasons of its own and logs nothing.
import Foundation

struct WhyContent: Equatable {
    struct Outlet: Equatable {
        let name: String
        let url: URL?
    }

    let reasons: [String]
    let notRecorded: String?
    let sourcesLine: String?
    let outlets: [Outlet]

    static let notRecordedSentence = "The reasons weren't recorded for this episode."

    init(_ why: SegmentWhy) {
        reasons = why.reasons
        notRecorded = why.recorded ? nil : Self.notRecordedSentence
        switch why.independentSources {
        case ..<1: sourcesLine = nil
        case 1: sourcesLine = "Backed by 1 source"
        default: sourcesLine = "Backed by \(why.independentSources) independent sources"
        }
        outlets = why.outlets.map { Outlet(name: $0.name, url: Self.link($0.url)) }
    }

    /// Only an absolute http or https URL with a host becomes a link.
    static func link(_ raw: String?) -> URL? {
        guard let raw, let url = URL(string: raw), let scheme = url.scheme?.lowercased(),
              scheme == "http" || scheme == "https",
              let host = url.host, !host.isEmpty else { return nil }
        return url
    }
}
