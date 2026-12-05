// What an API call can fail with (docs/specs/ios-app.md). No case carries the token, the request
// body or the response body (EI-8); `code` is the short `{"error": "..."}` string the server sends.
import Foundation

enum APIError: Error, Equatable, Sendable {
    case notSignedIn
    case notFound
    case unauthorized(String?)
    case forbidden(String?)
    case conflict(String?)
    case invalid(String?)
    case rateLimited
    case server(Int)
    case transport
    case decoding

    /// Maps a non-2xx status and the `error` code from its body.
    static func from(status: Int, code: String?) -> APIError {
        switch status {
        case 404: return .notFound
        case 401: return .unauthorized(code)
        case 403: return .forbidden(code)
        case 409: return .conflict(code)
        case 422: return .invalid(code)
        case 429: return .rateLimited
        default: return .server(status)
        }
    }
}
