// The one-tap subscribe links; formats match onboarding.app_links on the server. Pure, no logging
// (the feed URL is a secret, EI-8).
import Foundation

enum SubscribeLinks {
    /// Python's `quote(url, safe="")`: only letters, digits and `_.-~` stay as they are.
    private static let unreserved = CharacterSet(
        charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-~")

    static func make(feedURL: String) -> [(name: String, url: URL)] {
        let bare = feedURL.components(separatedBy: "://").last ?? feedURL
        let encoded = feedURL.addingPercentEncoding(withAllowedCharacters: unreserved) ?? feedURL
        let pairs = [
            ("Apple Podcasts", "podcast://" + bare),
            ("Overcast", "overcast://x-callback-url/add?url=" + encoded),
            ("Pocket Casts", "pktc://subscribe/" + bare),
        ]
        return pairs.compactMap { name, string in URL(string: string).map { (name, $0) } }
    }
}
