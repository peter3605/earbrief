// Pulls the sign-in token out of what the listener pasted (spec: ios-app.md, "Sign-in").
import Foundation

enum LinkToken {
    /// Accepts the emailed URL (any host, path ending `/signin/confirm`, query `t=`), a URL on the
    /// `earbrief` host with `t=`, or a bare URL-safe token of 20 to 200 characters. Anything else
    /// is nil.
    static func extract(from text: String) -> String? {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        if trimmed.contains("://") || trimmed.contains("?") {
            guard let parts = URLComponents(string: trimmed),
                  let value = parts.queryItems?.first(where: { $0.name == "t" })?.value,
                  !value.isEmpty
            else { return nil }
            let isConfirm = parts.path.hasSuffix("/signin/confirm")
            let isAppHost = parts.host?.lowercased() == "earbrief"
            return isConfirm || isAppHost ? value : nil
        }
        return trimmed.range(of: #"^[A-Za-z0-9_-]{20,200}$"#, options: .regularExpression) != nil
            ? trimmed : nil
    }
}
