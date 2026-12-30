// Sign-in, and the screen for an Apple ID with no invite (docs/specs/ios-app.md, "Sign-in and
// sign-up"). The state is in `AuthModel`. No email or link is logged (EI-8).
import AuthenticationServices
import SwiftUI

struct SignInView: View {
    let auth: AuthModel

    var body: some View {
        if auth.notInvited {
            NoInviteView(auth: auth)
        } else {
            SignInForm(auth: auth)
        }
    }
}

private struct SignInForm: View {
    let auth: AuthModel
    @State private var email = ""
    @State private var pasted = ""
    @State private var rawNonce = ""
    /// The button whose request is out.
    @State private var tapped = Tapped.apple
    @FocusState private var emailFocused: Bool
    @FocusState private var linkFocused: Bool

    private enum Tapped { case apple, email, link }

    var body: some View {
        GeometryReader { screen in
            ScrollView {
                SignInColumn(height: screen.size.height) {
                    SignInBars()
                    name
                    controls
                }
            }
            .scrollDismissesKeyboard(.interactively)
            // What scrolls up goes behind a strip of the same colour, not under the clock.
            .overlay(alignment: .top) {
                Theme.signal
                    .frame(height: screen.safeAreaInsets.top)
                    .offset(y: -screen.safeAreaInsets.top)
            }
        }
        .background(Theme.signal.ignoresSafeArea())
        .foregroundStyle(Theme.onSignal)
        .tint(Theme.onSignal)
        // The same in light and dark, with a status bar that can be read on the signal colour.
        .preferredColorScheme(.light)
        .onChange(of: auth.focusRequest, initial: true) { _, field in
            guard let field else { return }
            auth.focusDone()
            // The field may only now be coming onto the screen.
            Task {
                try? await Task.sleep(for: .milliseconds(100))
                switch field {
                case .email: emailFocused = true
                case .link: linkFocused = true
                }
            }
        }
    }

    private var name: some View {
        VStack(alignment: .leading, spacing: 14) {
            HeadingText(text: "Earbrief", role: .brand)
                .dynamicTypeSize(...DynamicTypeSize.accessibility1)
            Text("A few minutes of news, made for you each morning.")
                .themeFont(.lead)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, Theme.pageMargin)
        .padding(.top, 32)
    }

    private var controls: some View {
        VStack(spacing: 12) {
            apple
            if auth.isPasting { paste } else { emailing }
            Button {
                if auth.isPasting { auth.showEmailField() } else { auth.showPasteField() }
            } label: {
                Text(auth.isPasting ? "Use my email instead" : "I have a link")
                    .underline()
                    .themeFont(.value)
                    .frame(minHeight: Theme.minTarget)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(auth.isWorking)
            Text("Earbrief is invite-only for now.")
                .themeFont(.fine)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, Theme.pageMargin)
        .padding(.bottom, 16)
    }

    private var apple: some View {
        SignInWithAppleButton(.signIn) { request in
            rawNonce = AppleSignIn.configure(request)
        } onCompletion: { result in
            handleApple(result)
        }
        .signInWithAppleButtonStyle(Theme.signInAppleButtonStyle)
        .frame(height: Theme.buttonHeight)
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .disabled(auth.isWorking)
        .overlay(alignment: .trailing) {
            if auth.isWorking && tapped == .apple {
                ProgressView().tint(Theme.onPlayer).padding(.trailing, 16)
            }
        }
    }

    @ViewBuilder private var emailing: some View {
        failure
        label("Or use the email you were invited with").padding(.top, 14)
        BoxedField(
            label: "Or use the email you were invited with", prompt: "", text: $email, singleLine: true,
            ink: Theme.onSignal, fill: Theme.onPlayer, minHeight: Theme.buttonHeight, radius: 12,
            focus: $emailFocused
        )
        .textContentType(.emailAddress)
        .keyboardType(.emailAddress)
        .textInputAutocapitalization(.never)
        .autocorrectionDisabled()
        action("Email me a link", .email, isEmpty: email.trimmingCharacters(in: .whitespaces).isEmpty) {
            await auth.sendLink(email: email)
        }
    }

    @ViewBuilder private var paste: some View {
        if auth.linkRequested {
            Text(AuthModel.linkSent)
                .themeFont(.value)
                .frame(maxWidth: .infinity, alignment: .leading)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, 14)
        }
        failure
        label("Paste the link from your email").padding(.top, auth.linkRequested ? 0 : 14)
        BoxedField(
            label: "Paste the link from your email", prompt: "", text: $pasted, singleLine: true,
            ink: Theme.onSignal, fill: Theme.onPlayer, minHeight: Theme.buttonHeight, radius: 12,
            focus: $linkFocused
        )
        .textInputAutocapitalization(.never)
        .autocorrectionDisabled()
        action("Sign in", .link, isEmpty: pasted.trimmingCharacters(in: .whitespaces).isEmpty) {
            await auth.signIn(pastedLink: pasted)
        }
    }

    private func label(_ text: String) -> some View {
        Text(text)
            .themeFont(.value)
            .frame(maxWidth: .infinity, alignment: .leading)
            .fixedSize(horizontal: false, vertical: true)
            // The field says it.
            .accessibilityHidden(true)
    }

    /// In the signal colour's ink with a symbol: the danger red is too weak here.
    @ViewBuilder private var failure: some View {
        if let message = auth.message {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Image(systemName: "exclamationmark.triangle.fill").accessibilityHidden(true)
                Text(message).fixedSize(horizontal: false, vertical: true)
            }
            .themeFont(.bodyStrong)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func action(
        _ title: String, _ button: Tapped, isEmpty: Bool, run: @escaping () async -> Void
    ) -> some View {
        Button {
            tapped = button
            Task { await run() }
        } label: {
            HStack(spacing: 8) {
                if auth.isWorking && tapped == button { ProgressView().tint(Theme.onPlayer) }
                Text(title)
            }
        }
        .buttonStyle(InkButtonStyle())
        .disabled(isEmpty || auth.isWorking)
    }

    private func handleApple(_ result: Result<ASAuthorization, Error>) {
        if case .failure(let error) = result, AppleSignIn.isCancel(error) { return }
        guard case .success(let authorization) = result,
              let token = AppleSignIn.identityToken(from: authorization)
        else {
            auth.signInAppleFailed()
            return
        }
        let nonce = rawNonce
        tapped = .apple
        Task { await auth.signInWithApple(identityToken: token, nonce: nonce) }
    }
}

/// The bars, the name and the controls down a screen of `height`: the controls sit at the bottom,
/// and the bars shrink before anything has to scroll.
private struct SignInColumn: Layout {
    let height: CGFloat
    private let gap: CGFloat = 16

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? 0
        let rest = fitted(subviews[1], width) + fitted(subviews[2], width) + gap
        return CGSize(width: width, height: max(height, barsHeight(rest) + rest))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let width = bounds.width
        let name = fitted(subviews[1], width)
        let controls = fitted(subviews[2], width)
        let bars = barsHeight(name + controls + gap)
        subviews[0].place(at: bounds.origin, proposal: ProposedViewSize(width: width, height: bars))
        subviews[1].place(
            at: CGPoint(x: bounds.minX, y: bounds.minY + bars),
            proposal: ProposedViewSize(width: width, height: name))
        subviews[2].place(
            at: CGPoint(x: bounds.minX, y: bounds.maxY - controls),
            proposal: ProposedViewSize(width: width, height: controls))
    }

    private func barsHeight(_ rest: CGFloat) -> CGFloat { SignInBars.height(screen: height, rest: rest) }

    private func fitted(_ subview: LayoutSubview, _ width: CGFloat) -> CGFloat {
        subview.sizeThatFits(ProposedViewSize(width: width, height: nil)).height
    }
}

/// Four strips of the section colours. They say nothing.
struct SignInBars: View {
    static let tallest: CGFloat = 196
    static let shortest: CGFloat = 96
    private static let gap = Theme.blockGap
    private static let shares: [(key: String, share: CGFloat)] = [
        ("world", 74), ("tech", 50), ("business", 64), ("sports", 38),
    ]

    /// What is left over `rest` on a screen of `screen`, between the two limits.
    static func height(screen: CGFloat, rest: CGFloat) -> CGFloat {
        min(tallest, max(shortest, screen - rest))
    }

    var body: some View {
        GeometryReader { box in
            let total = Self.shares.reduce(0) { $0 + $1.share }
            let room = box.size.height - Self.gap * CGFloat(Self.shares.count - 1)
            VStack(spacing: Self.gap) {
                ForEach(Self.shares, id: \.key) { bar in
                    Theme.section(bar.key).frame(height: max(0, room * bar.share / total))
                }
            }
        }
        .accessibilityHidden(true)
    }
}

/// Apple said who this is, and that address has no invite.
struct NoInviteView: View {
    let auth: AuthModel

    static func waitlist(base: URL) -> URL { base.appendingPathComponent("waitlist") }

    var body: some View {
        MixPage(spacing: 16) {
            ScreenHeading(text: "You need an invite")
            Text("Earbrief is invite-only for now, and the email on this Apple ID isn't on the list.")
                .fixedSize(horizontal: false, vertical: true)
            Text(
                "If you were invited at another address, or you hid your email from us, "
                    + "sign in with the email that got the invite."
            )
            .fixedSize(horizontal: false, vertical: true)
            Button("Use my invite's email") { auth.useInviteEmail() }
                .buttonStyle(PrimaryButtonStyle())
            Link("Join the waitlist", destination: Self.waitlist(base: EarbriefApp.baseURL))
                .buttonStyle(OutlinedButtonStyle())
        }
        .themeFont(.body)
    }
}
