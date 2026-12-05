// Sign in with Apple helpers. The nonce is the part worth testing: the raw value goes to our
// server, and its SHA-256 hex goes to Apple, whose token carries that hash back (spec api.md).
// The authorization controller itself only runs on a signed build.
import AuthenticationServices
import CryptoKit
import Foundation
import Security

enum AppleSignIn {
    /// 32 random bytes from SecRandomCopyBytes as URL-safe base64, no padding.
    static func rawNonce() -> String {
        var bytes = [UInt8](repeating: 0, count: 32)
        let status = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        precondition(status == errSecSuccess, "no secure random bytes")
        return Data(bytes).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    /// Lowercase SHA-256 hex of the raw nonce.
    static func hashedNonce(_ raw: String) -> String {
        SHA256.hash(data: Data(raw.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    /// Prepares Apple's request and returns the raw nonce to keep until the reply.
    static func configure(_ request: ASAuthorizationAppleIDRequest) -> String {
        let raw = rawNonce()
        request.requestedScopes = [.email]
        request.nonce = hashedNonce(raw)
        return raw
    }

    /// True when the person closed Apple's sheet: nothing to show.
    static func isCancel(_ error: Error) -> Bool {
        (error as? ASAuthorizationError)?.code == .canceled
    }

    static func identityToken(from authorization: ASAuthorization) -> String? {
        guard let credential = authorization.credential as? ASAuthorizationAppleIDCredential,
              let data = credential.identityToken
        else { return nil }
        return String(data: data, encoding: .utf8)
    }
}
