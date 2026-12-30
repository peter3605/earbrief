// The app's look in one place (EAR-B49, decision 0038): colours by role, with the same light and
// dark values as the web's tokens in earbrief.css (decision 0030), the section colours, the type
// and the sizes. No other file names a colour; a test keeps it that way.
import AuthenticationServices
import SwiftUI
import UIKit

enum Theme {
    // MARK: colours

    /// Each role, the web token it mirrors and its two values. ThemeTests compares these with the CSS.
    enum Role: CaseIterable {
        case background, surface, panel, text, muted, faint, rule, control
        case primary, onPrimary, signal, onSignal, hero, onHero
        case playerBackground, onPlayer, playerIdle, playerButton, playerMuted, danger
        case sectionWorld, sectionBusiness, sectionTech, sectionScience, sectionSports, sectionNone
        case onSection

        var token: String {
            switch self {
            case .background: "--bg"
            case .surface: "--surface"
            case .panel: "--stage"
            case .text: "--text"
            case .muted: "--muted"
            case .faint: "--faint"
            case .rule: "--rule"
            case .control: "--control"
            case .primary: "--primary"
            case .onPrimary: "--on-primary"
            case .signal: "--signal"
            case .onSignal: "--on-signal"
            case .hero: "--hero"
            case .onHero: "--on-hero"
            case .playerBackground: "--closing"
            case .onPlayer: "--on-closing"
            case .playerIdle: "--player-idle"
            case .playerButton: "--player-button"
            case .playerMuted: "--player-muted"
            case .danger: "--danger"
            case .sectionWorld: "--section-world"
            case .sectionBusiness: "--section-business"
            case .sectionTech: "--section-tech"
            case .sectionScience: "--section-science"
            case .sectionSports: "--section-sports"
            case .sectionNone: "--section-none"
            case .onSection: "--on-section"
            }
        }

        var values: (light: UInt32, dark: UInt32) {
            switch self {
            case .background: (0xFFFFFF, 0x121029)
            case .surface: (0xFFFFFF, 0x1D1A45)
            case .panel: (0xF0EFFA, 0x262352)
            case .text: (0x1D1A45, 0xF4F3FF)
            case .muted: (0x4C4972, 0xC6C3E2)
            case .faint: (0x5F5C84, 0xACA8D0)
            case .rule: (0xD9D7EA, 0x3B3770)
            case .control: (0x8582A6, 0x8582C0)
            case .primary: (0x1D1A45, 0xFFC633)
            case .onPrimary: (0xFFFFFF, 0x1D1A45)
            case .signal: (0xFFC633, 0xFFC633)
            case .onSignal: (0x1D1A45, 0x1D1A45)
            case .hero: (0xFFC633, 0x1D1A45)
            case .onHero: (0x1D1A45, 0xF4F3FF)
            case .playerBackground: (0x1D1A45, 0x1D1A45)
            case .onPlayer: (0xFFFFFF, 0xFFFFFF)
            case .playerIdle: (0x5A568C, 0x5A568C)
            case .playerButton: (0x393572, 0x393572)
            case .playerMuted: (0xD5D2F0, 0xD5D2F0)
            case .danger: (0xB42318, 0xFF9A8F)
            case .sectionWorld: (0x8FD0F5, 0x8FD0F5)
            case .sectionBusiness: (0x9FE0B8, 0x9FE0B8)
            case .sectionTech: (0xC9C0FF, 0xC9C0FF)
            case .sectionScience: (0xF5B6DA, 0xF5B6DA)
            case .sectionSports: (0xFFA58B, 0xFFA58B)
            case .sectionNone: (0xCDD3E4, 0xCDD3E4)
            case .onSection: (0x1D1A45, 0x1D1A45)
            }
        }
    }

    /// A field's placeholder and a disabled filled button, both of which must still be read.
    static let placeholderRole = Role.faint
    static let disabledTextRole = Role.muted
    static let disabledFillRole = Role.panel

    /// "Change your mix" on the making screen: ink with white in light mode, pale with dark words
    /// in dark mode, where the ink would be the tab bar's colour.
    static let mixRowFillRole = Role.text
    static let mixRowTextRole = Role.background

    /// Apple's button, which has its own two looks: the one that stands out from the page.
    static func appleButtonStyle(_ scheme: ColorScheme) -> SignInWithAppleButton.Style {
        scheme == .dark ? .white : .black
    }

    /// Sign-in looks the same in light and dark, so its Apple button is always the black one.
    static var signInAppleButtonStyle: SignInWithAppleButton.Style { .black }

    static func uiColor(_ role: Role) -> UIColor {
        let values = role.values
        return UIColor { traits in
            let hex = traits.userInterfaceStyle == .dark ? values.dark : values.light
            return UIColor(
                red: CGFloat((hex >> 16) & 0xFF) / 255, green: CGFloat((hex >> 8) & 0xFF) / 255,
                blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
        }
    }

    static func color(_ role: Role) -> Color { Color(uiColor: uiColor(role)) }

    static var background: Color { color(.background) }
    static var surface: Color { color(.surface) }
    static var panel: Color { color(.panel) }
    static var text: Color { color(.text) }
    static var muted: Color { color(.muted) }
    static var faint: Color { color(.faint) }
    static var rule: Color { color(.rule) }
    static var primary: Color { color(.primary) }
    static var onPrimary: Color { color(.onPrimary) }
    static var signal: Color { color(.signal) }
    static var onSignal: Color { color(.onSignal) }
    static var playerBackground: Color { color(.playerBackground) }
    static var onPlayer: Color { color(.onPlayer) }
    static var danger: Color { color(.danger) }

    // MARK: sections

    /// The role for the API's section key. `politics`, `local`, no section and any key the app
    /// does not know are neutral. Text on any of them is `onSection`.
    static func sectionRole(_ key: String?) -> Role {
        switch key {
        case "world": .sectionWorld
        case "business": .sectionBusiness
        case "tech": .sectionTech
        case "science": .sectionScience
        case "sports": .sectionSports
        default: .sectionNone
        }
    }

    static func section(_ key: String?) -> Color { color(sectionRole(key)) }

    // MARK: spacing

    static let pageMargin: CGFloat = 20
    static let blockGap: CGFloat = 3
    static let cornerRadius: CGFloat = 10
    static let miniCornerRadius: CGFloat = 14
    static let minTarget: CGFloat = 44
    static let buttonHeight: CGFloat = 56

    // MARK: type

    enum TextRole: CaseIterable {
        case display, title, heading, story, body, bodyStrong, label, footnote, time, button
        case playerTitle, sheetTitle, chip, link, value
        /// Sign-in's name and line, and the headings of sign-up.
        case brand, lead, question, fine

        /// Size at the default text size, weight, the style it scales with, and tracking in ems.
        var spec: (size: CGFloat, weight: CGFloat, style: Font.TextStyle, tracking: CGFloat) {
            switch self {
            case .display: (42, 800, .largeTitle, -0.045)
            case .title: (28, 800, .title, -0.035)
            case .heading: (22, 800, .title2, -0.02)
            case .story: (19, 700, .title3, 0)
            case .body: (17, 400, .body, 0)
            case .bodyStrong: (16, 700, .body, 0)
            case .label: (13, 700, .footnote, 0)
            case .footnote: (13, 400, .footnote, 0)
            case .time: (15, 600, .subheadline, 0)
            case .button: (17, 700, .body, 0)
            case .playerTitle: (40, 800, .largeTitle, -0.04)
            case .sheetTitle: (30, 800, .title, -0.035)
            case .chip: (15, 700, .subheadline, 0)
            case .link: (17, 600, .body, 0)
            case .value: (16, 600, .body, 0)
            case .brand: (56, 800, .largeTitle, -0.045)
            case .lead: (21, 400, .title3, 0)
            case .question: (36, 800, .largeTitle, -0.045)
            case .fine: (16, 400, .footnote, 0)
            }
        }

        /// Figures of one width, so that a running time does not shift.
        var isTabular: Bool { self == .time }
    }

    static let fontName = "SchibstedGrotesk-Regular"
    /// The font file's `wght` axis, the four letters as a number.
    private static let weightAxis = 2_003_265_652

    /// The bundled variable font at a weight; the system font at the same weight if it is missing.
    static func uiFont(size: CGFloat, weight: CGFloat, tabular: Bool = false) -> UIFont {
        guard let base = UIFont(name: fontName, size: size) else {
            let system: UIFont.Weight =
                weight >= 800 ? .heavy : weight >= 700 ? .bold : weight >= 600 ? .semibold : .regular
            return tabular
                ? .monospacedDigitSystemFont(ofSize: size, weight: system)
                : .systemFont(ofSize: size, weight: system)
        }
        var attributes: [UIFontDescriptor.AttributeName: Any] = [
            UIFontDescriptor.AttributeName(rawValue: kCTFontVariationAttribute as String): [weightAxis: weight]
        ]
        if tabular {
            attributes[.featureSettings] = [
                [
                    UIFontDescriptor.FeatureKey.type: kNumberSpacingType,
                    UIFontDescriptor.FeatureKey.selector: kMonospacedNumbersSelector,
                ]
            ]
        }
        return UIFont(descriptor: base.fontDescriptor.addingAttributes(attributes), size: size)
    }

    /// Navigation bar titles are UIKit's, so they get the font and colours through its appearance.
    @MainActor
    static func applyBarAppearance() {
        let appearance = UINavigationBarAppearance()
        // The bar keeps the system's background: an opaque one hides large titles on iOS 26.
        appearance.titleTextAttributes = [
            .foregroundColor: uiColor(.text),
            .font: UIFontMetrics(forTextStyle: .headline).scaledFont(
                for: uiFont(size: 17, weight: 700), maximumPointSize: 22),
        ]
        appearance.largeTitleTextAttributes = [
            .foregroundColor: uiColor(.text),
            .font: UIFontMetrics(forTextStyle: .largeTitle).scaledFont(
                for: uiFont(size: 34, weight: 800), maximumPointSize: 46),
        ]
        UINavigationBar.appearance().standardAppearance = appearance
    }
}

private struct ThemeFont: ViewModifier {
    @ScaledMetric private var size: CGFloat
    private let role: Theme.TextRole

    init(_ role: Theme.TextRole) {
        self.role = role
        _size = ScaledMetric(wrappedValue: role.spec.size, relativeTo: role.spec.style)
    }

    func body(content: Content) -> some View {
        content
            .font(Font(Theme.uiFont(size: size, weight: role.spec.weight, tabular: role.isTabular)))
            .tracking(role.spec.tracking * size)
    }
}

extension View {
    func themeFont(_ role: Theme.TextRole) -> some View { modifier(ThemeFont(role)) }

    /// The page's colours, for a `List` or `Form` screen. Rows take `themedRows()`.
    func themedScreen() -> some View {
        scrollContentBackground(.hidden)
            .background(Theme.background)
            .foregroundStyle(Theme.text)
            .themeFont(.body)
            .tint(Theme.primary)
    }

    func themedRows() -> some View { listRowBackground(Theme.panel) }
}

/// A screen's heading with its lines as close as the drawings have them. `Text` cannot set lines
/// closer than the font's own, so each word is a view and the layout places the lines. VoiceOver
/// reads it as one heading.
struct HeadingText: View {
    let text: String
    private let role: Theme.TextRole
    @ScaledMetric private var size: CGFloat

    init(text: String, role: Theme.TextRole = .display) {
        self.text = text
        self.role = role
        _size = ScaledMetric(wrappedValue: role.spec.size, relativeTo: role.spec.style)
    }

    var body: some View {
        HeadingLines(lineHeight: size * 1.05, space: size * 0.2) {
            ForEach(Array(text.split(separator: " ").enumerated()), id: \.offset) { _, word in
                Text(word).themeFont(role)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(text)
        .accessibilityAddTraits(.isHeader)
    }
}

/// Words in lines `lineHeight` apart. The first and last lines keep the font's full height, so no
/// glyph leaves the frame.
private struct HeadingLines: Layout {
    let lineHeight: CGFloat
    let space: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        arrange(width: proposal.width ?? .infinity, subviews).size
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for (subview, frame) in zip(subviews, arrange(width: bounds.width, subviews).frames) {
            subview.place(
                at: CGPoint(x: bounds.minX + frame.minX, y: bounds.minY + frame.minY),
                proposal: ProposedViewSize(frame.size))
        }
    }

    private func arrange(width: CGFloat, _ subviews: Subviews) -> (frames: [CGRect], size: CGSize) {
        var frames: [CGRect] = []
        var x: CGFloat = 0
        var y: CGFloat = 0
        var extra: CGFloat = 0  // of a word too long for one line, which wraps by itself
        var size = CGSize.zero
        for subview in subviews {
            let natural = subview.sizeThatFits(.unspecified)
            let fitted =
                natural.width > width ? subview.sizeThatFits(ProposedViewSize(width: width, height: nil)) : natural
            if x > 0, x + space + fitted.width > width {
                y += lineHeight + extra
                x = 0
                extra = 0
            } else if x > 0 {
                x += space
            }
            frames.append(CGRect(origin: CGPoint(x: x, y: y), size: fitted))
            x += fitted.width
            extra = max(extra, fitted.height - natural.height)
            size.width = max(size.width, x)
            size.height = max(size.height, y + fitted.height)
        }
        return (frames, size)
    }
}

/// The full-width ink button on the signal colour, the same in light and dark. Disabled it keeps
/// its ink, with paler words that are still read.
struct InkButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        let shape = RoundedRectangle(cornerRadius: 12)
        configuration.label
            .themeFont(.button)
            .frame(maxWidth: .infinity, minHeight: Theme.buttonHeight)
            .padding(.horizontal, 16)
            .foregroundStyle(isEnabled ? Theme.onPlayer : Theme.color(.playerMuted))
            .background(Theme.playerBackground, in: shape)
            .contentShape(shape)
            .opacity(configuration.isPressed ? 0.8 : 1)
    }
}

/// The full-width filled button.
struct PrimaryButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .themeFont(.button)
            .frame(maxWidth: .infinity, minHeight: Theme.buttonHeight)
            .padding(.horizontal, 16)
            .modifier(FilledLook())
            .opacity(configuration.isPressed ? 0.8 : 1)
    }
}

/// A filled button's colours. Disabled ones are outlined on the panel colour, not faded, so the
/// words stay readable in both appearances.
struct FilledLook: ViewModifier {
    @Environment(\.isEnabled) private var isEnabled

    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: Theme.cornerRadius)
        content
            .foregroundStyle(isEnabled ? Theme.onPrimary : Theme.color(Theme.disabledTextRole))
            .background(isEnabled ? Theme.primary : Theme.color(Theme.disabledFillRole), in: shape)
            .overlay { if !isEnabled { shape.strokeBorder(Theme.color(.control), lineWidth: 1) } }
    }
}
