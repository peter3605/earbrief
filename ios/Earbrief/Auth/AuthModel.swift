// The signed-in state and the sentences shown for each failure (spec: ios-app.md, "Sign-in").
// Nothing here logs; tokens, links and emails stay out of every message (EI-8).
import Foundation
import Observation
import UIKit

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
    /// The launch check stopped because the token could not be read.
    private var isTokenUnreadable = false
    /// The last check the app started by itself, so a test can wait for it.
    private(set) var recovery: Task<Void, Never>?
    /// A link was asked for, and the paste field says it is on its way.
    private(set) var linkRequested = false
    private(set) var isWorking = false
    /// Sign-in shows the field for the emailed link in place of the email field.
    private(set) var isPasting = false
    /// The field sign-in should move the focus to, until `focusDone()`.
    private(set) var focusRequest: SignInField?
    /// Apple's sign-in found no invite: its own screen, not a sentence under a button.
    private(set) var notInvited = false

    enum SignInField: Equatable { case email, link }

    static let linkSent =
        "If that address has an invite, a link is on its way. Copy it from the email and paste it here."

    /// Called when the session ends (sign-out, account deletion, or a session the server no
    /// longer knows), before the state changes: the app clears the listen queue and downloads.
    var onSessionEnd: (@MainActor () -> Void)?
    /// Called at each launch check and retry.
    var onStart: (@MainActor () -> Void)?

    private let api: any EarbriefAPI
    private let tokens: any TokenStore
    private let saved: SavedEpisodes?
    private let announce: Announce
    /// Moves on when a login begins or ends, so a reply asked for by another login is discarded.
    private(set) var login = 0
    /// The login ended or changed while a request was out.
    private struct LoginChanged: Error {}
    /// Signed in from the saved copy, with the server still to confirm it.
    private(set) var isUnverified = false

    init(
        api: any EarbriefAPI, tokens: any TokenStore, saved: SavedEpisodes? = nil,
        center: NotificationCenter = .default, announce: @escaping Announce = Announcer.post
    ) {
        self.api = api
        self.tokens = tokens
        self.saved = saved
        self.announce = announce
        api.unauthenticated.subscribe { [weak self] in self?.sessionUnauthenticated() }
        // After an unlock or a return to the app the token may be readable: check without a tap.
        for name in [
            UIApplication.didBecomeActiveNotification,
            UIApplication.protectedDataDidBecomeAvailableNotification,
        ] {
            _ = center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.recover() }
            }
        }
    }

    private func recover() {
        guard isTokenUnreadable else { return }
        recovery = Task { await start() }
    }

    /// The client cleared the token after a 401 `unauthenticated`; the sign-in screen is the message.
    private func sessionUnauthenticated() {
        guard state != .signedOut else { return }
        endSession()
    }

    /// The end of a login: the app clears what it kept, and replies still out are discarded.
    private func endSession() {
        login += 1
        isUnverified = false
        isTokenUnreadable = false
        isPasting = false
        linkRequested = false
        notInvited = false
        focusRequest = nil
        onSessionEnd?()
        state = .signedOut
    }

    /// The launch check, and the retry.
    func start() async {
        loadError = nil
        saved?.reload()
        onStart?()
        isTokenUnreadable = false
        switch tokens.lookup() {
        case .token:
            await loadMe()
        case .missing:
            // Whatever an earlier login left behind goes, as at its end.
            saved?.clear()
            endSession()
        case .locked:
            // There may well be a login: keep everything and offer the retry.
            isTokenUnreadable = true
            loadError = Self.sentence(for: APIError.notSignedIn)
        }
    }

    /// The check again after signing in from the saved copy, silently: only a 401 or 404 changes
    /// anything when it fails.
    func recheck() async {
        guard isUnverified, case .signedIn = state else { return }
        do {
            try await signedInAsCurrent()
        } catch APIError.notFound {
            tokens.clear()
            endSession()
        } catch APIError.unauthorized("unauthenticated") {
            // Signed out through the hook.
        } catch {}
    }

    /// Asks who is signed in and keeps the answer. A reply, good or bad, that lands after the login
    /// ended or changed throws `LoginChanged` and nothing is touched (EI-4).
    private func signedInAsCurrent() async throws {
        let asked = login
        let ticket = saved?.ticket
        let me: Me
        do {
            me = try await api.me()
        } catch {
            throw asked == login ? error : LoginChanged()
        }
        guard asked == login else { throw LoginChanged() }
        if let ticket { saved?.save(me: me, ticket: ticket) }
        isUnverified = false
        state = .signedIn(me)
    }

    private func loadMe() async {
        do {
            try await signedInAsCurrent()
        } catch is LoginChanged {
        } catch APIError.notFound {
            tokens.clear()
            endSession()
        } catch APIError.notSignedIn {
            state = .signedOut
        } catch APIError.unauthorized("unauthenticated") {
            // The client already cleared the token and moved to .signedOut through the hook.
            state = .signedOut
        } catch let error as APIError where error.isUnreachable && saved?.me != nil {
            if let me = saved?.me {
                isUnverified = true
                state = .signedIn(me)
            }
        } catch {
            loadError = Self.sentence(for: error)
        }
    }

    func sendLink(email: String) async {
        await work {
            linkRequested = false
            do {
                try await api.requestSigninLink(email: email.trimmingCharacters(in: .whitespacesAndNewlines))
                linkRequested = true
                isPasting = true
                focusRequest = .link
                announce(Self.linkSent)
            } catch {
                fail(Self.sentence(for: error))
            }
        }
    }

    /// "I have a link".
    func showPasteField() {
        swap(toPasting: true)
        focusRequest = .link
    }

    /// "Use my email instead".
    func showEmailField() { swap(toPasting: false) }

    /// "Use my invite's email", from the no-invite screen.
    func useInviteEmail() {
        swap(toPasting: false)
        notInvited = false
        focusRequest = .email
    }

    func focusDone() { focusRequest = nil }

    private func swap(toPasting: Bool) {
        isPasting = toPasting
        linkRequested = false
        message = nil
    }

    private func fail(_ sentence: String) {
        message = sentence
        announce(sentence)
    }

    func signIn(pastedLink: String) async {
        guard let token = LinkToken.extract(from: pastedLink) else {
            fail("That doesn't look like the link from the email. Paste the whole link.")
            return
        }
        await work {
            do {
                try await api.signIn(linkToken: token)
                await finishSignIn()
            } catch {
                fail(Self.sentence(for: error))
            }
        }
    }

    func signInWithApple(identityToken: String, nonce: String) async {
        await work {
            do {
                try await api.signInWithApple(identityToken: identityToken, nonce: nonce)
                await finishSignIn()
            } catch APIError.forbidden("not_invited") {
                notInvited = true
                announce("You need an invite")
            } catch {
                fail(Self.sentence(for: error))
            }
        }
    }

    func linkApple(identityToken: String, nonce: String) async {
        await work {
            let asked = login
            do {
                try await api.linkApple(identityToken: identityToken, nonce: nonce)
                guard asked == login else { return }
                try await signedInAsCurrent()
            } catch is LoginChanged {
            } catch {
                guard asked == login else { return }
                if case APIError.unauthorized("unauthenticated") = error {
                    // Signed out through the hook; the sign-in screen is the message.
                    state = .signedOut
                } else {
                    message = Self.sentence(for: error)
                }
            }
        }
    }

    /// Re-reads `me()` (after onboarding, or a 409 `already_started`). A failure keeps the state and
    /// returns its sentence for the caller to show.
    @discardableResult
    func refresh() async -> String? {
        do {
            try await signedInAsCurrent()
        } catch is LoginChanged {
            return nil
        } catch APIError.notFound {
            tokens.clear()
            endSession()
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

    /// The server took a new time zone: its reply goes into `me` and the saved copy, so no second
    /// request has to succeed. The caller checks `liveLogin()` first (EI-4).
    func timeZoneSaved(_ reply: TimeZoneReply) {
        guard case .signedIn(let me) = state, let listener = me.listener else { return }
        let fresh = Me(
            email: me.email, status: me.status, appleLinked: me.appleLinked,
            listener: ListenerInfo(
                name: listener.name, started: listener.started, timeZone: reply.timeZone,
                delivery: reply.delivery))
        if let saved { saved.save(me: fresh, ticket: saved.ticket) }
        state = .signedIn(fresh)
    }

    /// Apple's sheet failed before we had a token. Cancelling is not a failure; callers check
    /// `AppleSignIn.isCancel` first.
    func appleFailed() {
        message = Self.sentence(for: APIError.unauthorized("invalid_token"))
    }

    /// The same on the sign-in screen, which has no other way to hear of it.
    func signInAppleFailed() {
        appleFailed()
        if let message { announce(message) }
    }

    func signOut() async {
        await work {
            let asked = login
            try? await api.signOut()
            guard asked == login else { return }
            tokens.clear()
            endSession()
        }
    }

    func deleteAccount() async {
        await work {
            let asked = login
            do {
                try await api.deleteAccount()
                guard asked == login else { return }
                endSession()
            } catch {
                guard asked == login else { return }
                switch error as? APIError {
                case .notFound:
                    tokens.clear()
                    endSession()
                case .unauthorized("unauthenticated"):
                    state = .signedOut
                default:
                    message = Self.sentence(for: error)
                }
            }
        }
    }

    func clearMessage() { message = nil }

    /// Whether the login held now is still there, for work that outlives a screen: false once it
    /// ends, so nothing waiting is sent as whoever signs in next (EI-4).
    func liveLogin() -> @MainActor () -> Bool {
        let asked = login
        return { [weak self] in
            guard let self, login == asked, case .signedIn = state else { return false }
            return true
        }
    }

    private func finishSignIn() async {
        login += 1
        do {
            try await signedInAsCurrent()
        } catch is LoginChanged {
        } catch {
            fail(Self.sentence(for: error))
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
