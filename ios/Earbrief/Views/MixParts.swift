// What Your mix, Settings and the screens under them are drawn from (EAR-B52): the page, the back
// button, the wrapping chips, the rows and the switch.
import SwiftUI

/// A scrolling page with no system title bar. `back` names the screen under a pushed one.
struct MixPage<Content: View>: View {
    var back: String? = nil
    var spacing: CGFloat = 0
    @ViewBuilder let content: Content
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let back { backButton(back) }
            ScrollView {
                VStack(alignment: .leading, spacing: spacing) { content }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, Theme.pageMargin)
                    .padding(.top, back == nil ? 12 : 4)
                    .padding(.bottom, 20)
            }
            .scrollDismissesKeyboard(.interactively)
            .clipped()
        }
        .background(Theme.background.ignoresSafeArea())
        .foregroundStyle(Theme.text)
        .toolbar(.hidden, for: .navigationBar)
        // With the system's bar hidden its swipe and escape go too, so both are given back.
        .simultaneousGesture(DragGesture().onEnded { drag in
            if back != nil, drag.startLocation.x < 24, drag.translation.width > 80 { dismiss() }
        })
        .accessibilityAction(.escape) { if back != nil { dismiss() } }
    }

    private func backButton(_ title: String) -> some View {
        Button { dismiss() } label: {
            HStack(spacing: 6) {
                Image(systemName: "chevron.backward").accessibilityHidden(true)
                Text(title)
            }
            .themeFont(.link)
            .frame(minHeight: Theme.minTarget)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .padding(.horizontal, Theme.pageMargin)
        .dynamicTypeSize(...DynamicTypeSize.accessibility2)
    }
}

/// A line that says what went wrong, in the page's warning colour.
struct WarningLine: View {
    let text: String

    var body: some View {
        Text(text)
            .themeFont(.body)
            .foregroundStyle(Theme.danger)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// Views side by side, wrapping into lines. One wider than a line is given the line's width.
struct WrapLayout: Layout {
    var spacing: CGFloat = 8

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
        var line: CGFloat = 0
        var size = CGSize.zero
        for subview in subviews {
            var fitted = subview.sizeThatFits(.unspecified)
            if fitted.width > width { fitted = subview.sizeThatFits(ProposedViewSize(width: width, height: nil)) }
            if x > 0, x + fitted.width > width {
                y += line + spacing
                x = 0
                line = 0
            }
            frames.append(CGRect(origin: CGPoint(x: x, y: y), size: fitted))
            x += fitted.width + spacing
            line = max(line, fitted.height)
            size.width = max(size.width, x - spacing)
            size.height = max(size.height, y + line)
        }
        return (frames, size)
    }
}

/// A topic that is on or off.
struct TopicChip: View {
    let name: String
    let sectionKey: String?
    let hint: String
    let isOn: Bool
    /// Sign-up's button: half the width, taller, the words at the leading edge.
    var isLarge = false
    let tap: () -> Void
    @Environment(\.accessibilityDifferentiateWithoutColor) private var withoutColor

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: isLarge ? 12 : Theme.cornerRadius)
        Button(action: tap) {
            HStack(spacing: 6) {
                if isOn && withoutColor { Image(systemName: "checkmark").accessibilityHidden(true) }
                Text(name).fixedSize(horizontal: false, vertical: true)
            }
            .themeFont(.button)
            .multilineTextAlignment(.leading)
            .padding(.horizontal, isLarge ? 14 : 15)
            .padding(.vertical, 6)
            .frame(
                maxWidth: isLarge ? .infinity : nil, minHeight: isLarge ? 68 : 46,
                maxHeight: isLarge ? .infinity : nil, alignment: isLarge ? .leading : .center)
            .foregroundStyle(isOn ? Theme.color(.onSection) : Theme.text)
            .background(isOn ? Theme.section(sectionKey) : Theme.background, in: shape)
            .overlay(shape.strokeBorder(isOn ? Theme.text : Theme.color(.control), lineWidth: 2))
            .contentShape(shape)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(name)
        .accessibilityHint(hint)
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}

/// A field drawn as an outlined box, all of which takes a touch. A `TextField` keeps to the height of
/// its text whatever frame it is given, so this is an editor, sized by a hidden copy of the words.
struct BoxedField: View {
    let label: String
    let prompt: String
    @Binding var text: String
    /// Return ends the typing instead of starting a line.
    var singleLine = false
    /// The border and the words, and what is behind them.
    var ink: Color = Theme.text
    var fill: Color = .clear
    var minHeight: CGFloat = 52
    var radius: CGFloat = Theme.cornerRadius
    /// For a screen that moves the focus here itself.
    var focus: FocusState<Bool>.Binding? = nil
    @FocusState private var focused: Bool

    var body: some View {
        // An empty last line still needs its height.
        Text(text.isEmpty || text.hasSuffix("\n") ? text + " " : text)
            .hidden()
            .accessibilityHidden(true)
            .frame(maxWidth: .infinity, alignment: .leading)
            .overlay {
                TextEditor(text: $text)
                    .focused(focus ?? $focused)
                    .scrollContentBackground(.hidden)
                    .scrollDisabled(true)
                    // The editor insets its own text by 5 across and 8 down. More room below
                    // makes it 44 high around one line.
                    .padding(.horizontal, -5)
                    .padding(.top, -8)
                    .padding(.bottom, -16)
                    .accessibilityLabel(label)
            }
            .overlay(alignment: .leading) {
                if text.isEmpty {
                    Text(prompt)
                        .lineLimit(1)
                        .foregroundStyle(Theme.color(Theme.placeholderRole))
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, singleLine ? 0 : 12)
            .frame(minHeight: minHeight)
            .themeFont(.body)
            .background(fill, in: RoundedRectangle(cornerRadius: radius))
            .overlay(
                RoundedRectangle(cornerRadius: radius).strokeBorder(ink, lineWidth: 2)
                    .allowsHitTesting(false))
            // The editor stops short of the box's edge; a tap there is for it too.
            .contentShape(Rectangle())
            .onTapGesture { setFocus(true) }
            .onChange(of: text) { _, new in
                if singleLine, new.contains("\n") {
                    text = new.replacingOccurrences(of: "\n", with: "")
                    setFocus(false)
                }
            }
    }

    private func setFocus(_ value: Bool) {
        if let focus { focus.wrappedValue = value } else { focused = value }
    }
}

/// The hairline between rows.
struct Hairline: View {
    var body: some View { Theme.rule.frame(height: 1).accessibilityHidden(true) }
}

/// The drawn switch: the whole row turns it, and VoiceOver hears an ordinary switch.
struct RowSwitchStyle: ToggleStyle {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeBody(configuration: Configuration) -> some View {
        Button { configuration.isOn.toggle() } label: {
            HStack(spacing: 14) {
                configuration.label
                    .frame(maxWidth: .infinity, alignment: .leading)
                Capsule()
                    .fill(configuration.isOn ? Theme.text : Theme.color(.control))
                    .frame(width: 56, height: 32)
                    .overlay(alignment: configuration.isOn ? .trailing : .leading) {
                        Circle().fill(Theme.background).frame(width: 26, height: 26).padding(3)
                    }
                    .animation(reduceMotion ? nil : .easeInOut(duration: 0.15), value: configuration.isOn)
            }
            .frame(minHeight: 64)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityRepresentation {
            Toggle(isOn: configuration.$isOn) { configuration.label }
        }
    }
}

/// A settings row: a name, what it is set to, and a chevron where it leads somewhere. A value that
/// does not fit beside the name goes under it.
struct SettingRow: View {
    let title: String
    var value: String? = nil
    var leads = true

    /// Ordinary digits: with figures of one width an email reads as if it had spaces.
    static let valueRole = Theme.TextRole.value

    var body: some View {
        HStack(spacing: 10) {
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 10) {
                    name.lineLimit(1)
                    Spacer(minLength: 10)
                    if let value { detail(value).lineLimit(1) }
                }
                VStack(alignment: .leading, spacing: 4) {
                    name.fixedSize(horizontal: false, vertical: true)
                    if let value { detail(value).fixedSize(horizontal: false, vertical: true) }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            if leads {
                Image(systemName: "chevron.forward")
                    .font(.body.weight(.semibold))
                    .accessibilityHidden(true)
            }
        }
        .padding(.vertical, 8)
        .frame(minHeight: 58)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }

    private var name: some View { Text(title).themeFont(.link) }
    private func detail(_ value: String) -> some View {
        Text(value).themeFont(Self.valueRole).foregroundStyle(Theme.faint)
    }
}

/// The filled button beside a field. The system's plain style would fade it while disabled.
struct BesideFieldButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .themeFont(.button)
            .padding(.horizontal, 18)
            .frame(minWidth: 70, minHeight: 52)
            .modifier(FilledLook())
            .opacity(configuration.isPressed ? 0.8 : 1)
    }
}

/// The full-width outlined button.
struct OutlinedButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        let shape = RoundedRectangle(cornerRadius: 12)
        configuration.label
            .themeFont(.button)
            .frame(maxWidth: .infinity, minHeight: Theme.buttonHeight)
            .padding(.horizontal, 16)
            .foregroundStyle(Theme.text)
            .overlay(shape.strokeBorder(Theme.text, lineWidth: 2))
            .contentShape(shape)
            .opacity(configuration.isPressed ? 0.6 : 1)
    }
}
