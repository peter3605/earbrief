// Where the bearer token lives. Only the Keychain, on this device only (EI-8): the token is never
// written to defaults, a file or a log.
import Foundation
import Security

/// What a look for the token found. `locked` is "could not read", not `missing`: the phone has not
/// been unlocked since it started, or the Keychain failed some other way, so a token may be there.
enum TokenLookup: Equatable {
    case token(String)
    case missing
    case locked
}

protocol TokenStore: Sendable {
    func load() -> String?
    func lookup() -> TokenLookup
    func save(_ token: String)
    func clear()
}

extension TokenStore {
    func lookup() -> TokenLookup { load().map(TokenLookup.token) ?? .missing }
}

struct KeychainTokenStore: TokenStore {
    static let service = "dev.peterho.earbrief.session"
    private let account = "session"

    init() {}

    private var base: [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: Self.service,
            kSecAttrAccount as String: account,
        ]
    }

    func load() -> String? {
        if case .token(let token) = lookup() { return token }
        return nil
    }

    func lookup() -> TokenLookup {
        var query = base
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &out)
        return Self.answer(status: status, data: out as? Data)
    }

    /// Only "no such item", or an item that is not a token, means there is none.
    static func answer(status: OSStatus, data: Data?) -> TokenLookup {
        switch status {
        case errSecSuccess:
            guard let data, let token = String(data: data, encoding: .utf8), !token.isEmpty
            else { return .missing }
            return .token(token)
        case errSecItemNotFound:
            return .missing
        default:
            return .locked
        }
    }

    func save(_ token: String) {
        clear()
        var item = base
        item[kSecValueData as String] = Data(token.utf8)
        item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(item as CFDictionary, nil)
    }

    func clear() {
        SecItemDelete(base as CFDictionary)
    }
}

/// For tests and previews.
final class MemoryTokenStore: TokenStore, @unchecked Sendable {
    private let lock = NSLock()
    private var token: String?

    init(token: String? = nil) { self.token = token }

    func load() -> String? { lock.withLock { token } }
    func save(_ token: String) { lock.withLock { self.token = token } }
    func clear() { lock.withLock { token = nil } }
}
