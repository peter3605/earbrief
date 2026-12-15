// The signed-in state and the sentences shown for each failure (spec: ios-app.md, "Sign-in").
// Nothing here logs; tokens, links and emails stay out of every message (EI-8).
import Foundation
import Observation

@MainActor
@Observable
final class AuthModel {
    enum State: Equatable {
        case checking
        case signedOut
        case signedIn(Me)
    }

    private(set) var state: State = .checking
    /// The sentence for the last failed action, for the view to show.
    private(set) var message: String?
    /// Set when the launch check could not reach the server; the token is kept and the view
    /// offers a retry.
    private(set) var loadError: String?
    private(set) var linkRequested = false
    private(set) var isWorking = false

    /// Called when the session ends (sign-out, account deletion, or a session the server no
    /// longer knows), before the state changes: the app clears the listen queue and downloads.
    var onSessionEnd: (@MainActor () -> Void)?

    private let api: any EarbriefAPI
    private let tokens: any TokenStore

    init(api: any EarbriefAPI, tokens: any TokenStore) {
        self.api = api
        self.tokens = tokens
        api.unauthenticated.subscribe { [weak self] in self?.sessionUnauthenticated() }
    }

    /// The client cleared the token after a 401 `unauthenticated`; the sign-in screen is the message.
    private func sessionUnauthenticated() {
        guard state != .signedOut else { return }
        onSessionEnd?()
        state = .signedOut
    }

    /// The launch check, and the retry.
    func start() async {
        loadError = nil
        guard tokens.load() != nil else {
            state = .signedOut
            return
        }
        await loadMe()
    }

    private func loadMe() async {
        do {
            state = .signedIn(try await api.me())
        } catch APIError.notFound {
            tokens.clear()
            onSessionEnd?()
            state = .signedOut
        } catch APIError.notSignedIn {
            state = .signedOut
        } catch APIError.unauthorized("unauthenticated") {
            // The client already cleared the token and moved to .signedOut through the hook.
            state = .signedOut
        } catch {
            loadError = Self.sentence(for: error)
        }
    }

    func sendLink(email: String) async {
        await work {
            do {
                try await api.requestSigninLink(email: email.trimmingCharacters(in: .whitespacesAndNewlines))
                linkRequested = true
            } catch {
                message = Self.sentence(for: error)
            }
        }
    }

    func signIn(pastedLink: String) async {
        guard let token = LinkToken.extract(from: pastedLink) else {
            message = "That doesn't look like the link from the email. Paste the whole link."
            return
        }
        await work {
            do {
                try await api.signIn(linkToken: token)
                await finishSignIn()
            } catch {
                message = Self.sentence(for: error)
            }
        }
    }

    func signInWithApple(identityToken: String, nonce: String) async {
        await work {
            do {
                try await api.signInWithApple(identityToken: identityToken, nonce: nonce)
                await finishSignIn()
            } catch {
                message = Self.sentence(for: error)
            }
        }
    }

    func linkApple(identityToken: String, nonce: String) async {
        await work {
            do {
                try await api.linkApple(identityToken: identityToken, nonce: nonce)
                state = .signedIn(try await api.me())
            } catch APIError.unauthorized("unauthenticated") {
                // Signed out through the hook; the sign-in screen is the message.
                state = .signedOut
            } catch {
                message = Self.sentence(for: error)
            }
        }
    }

    /// Re-reads `me()` (after onboarding, or a 409 `already_started`). A failure keeps the state and
    /// returns its sentence for the caller to show.
    @discardableResult
    func refresh() async -> String? {
        do {
            state = .signedIn(try await api.me())
        } catch APIError.notFound {
            tokens.clear()
            onSessionEnd?()
            state = .signedOut
        } catch APIError.unauthorized("unauthenticated") {
            // Signed out through the hook; nothing to show.
            return nil
        } catch {
            let sentence = Self.sentence(for: error)
            message = sentence
            return sentence
        }
        return nil
    }

    /// Apple's sheet failed before we had a token. Cancelling is not a failure; callers check
    /// `AppleSignIn.isCancel` first.
    func appleFailed() {
        message = Self.sentence(for: APIError.unauthorized("invalid_token"))
    }

    func signOut() async {
        await work {
            try? await api.signOut()
            tokens.clear()
            onSessionEnd?()
            state = .signedOut
        }
    }

    func deleteAccount() async {
        await work {
            do {
                try await api.deleteAccount()
                onSessionEnd?()
                state = .signedOut
            } catch APIError.notFound {
                tokens.clear()
                onSessionEnd?()
                state = .signedOut
            } catch APIError.unauthorized("unauthenticated") {
                state = .signedOut
            } catch {
                message = Self.sentence(for: error)
            }
        }
    }

    func clearMessage() { message = nil }

    private func finishSignIn() async {
        do {
            state = .signedIn(try await api.me())
        } catch {
            message = Self.sentence(for: error)
        }
    }

    private func work(_ body: () async -> Void) async {
        isWorking = true
        message = nil
        await body()
        isWorking = false
    }

    nonisolated static func sentence(for error: Error) -> String {
        switch error as? APIError {
        case .unauthorized("invalid_link"):
            "That link has expired or was already used. Ask for a new one."
        case .unauthorized("invalid_token"):
            "Sign in with Apple did not work. Try again."
        case .forbidden("not_invited"):
            "This Apple ID's email has no invite. Join the waitlist at earbrief.peterho.dev, or sign in with your invite's email."
        case .conflict("apple_conflict"):
            "That Apple ID is linked to a different account."
        case .forbidden("admin"):
            "The admin account can't be deleted here."
        case .conflict("busy"):
            "Your episode is being built. Try again in an hour."
        case .rateLimited:
            "Too many tries. Wait an hour and try again."
        case .transport:
            "Can't reach earbrief. Check your connection."
        default:
            "Something went wrong. Try again."
        }
    }
}
