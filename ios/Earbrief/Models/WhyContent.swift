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
    static let checkedSentence =
        "Names and numbers in this story were checked against the reporting it came from before it was voiced."

    /// The server's reasons, in order, as one paragraph; nil when it sent none.
    var paragraph: String? { reasons.isEmpty ? nil : reasons.joined(separator: " ") }
    /// "Reported by two outlets", counting the outlets listed; nil with none.
    var outletsHeading: String? {
        guard !outlets.isEmpty else { return nil }
        return "Reported by \(CountWords.number(outlets.count)) outlet\(outlets.count == 1 ? "" : "s")"
    }
    /// The "Backed by" line, when it says something the outlet count does not.
    var backedLine: String? { independentSources == outlets.count ? nil : sourcesLine }
    /// Only a story with an outlet is said to have been checked against it (EI-2).
    var checked: String? { outlets.isEmpty ? nil : Self.checkedSentence }

    private let independentSources: Int

    init(_ why: SegmentWhy) {
        reasons = why.reasons
        independentSources = why.independentSources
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
