// The sources-and-why sheet for one story (EAR-B51): a header in the section's colour, then why it
// was picked, who reported it and what was checked. Shows data already in the episode reply: no
// network call, no player call. The words are WhyContent's.
import SwiftUI

struct SegmentWhyView: View {
    let title: String
    let section: String?
    let content: WhyContent
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                header
                VStack(alignment: .leading, spacing: 32) {
                    reasons
                    outlets
                    checked
                }
                .padding(.horizontal, Theme.pageMargin)
                .padding(.vertical, 28)
            }
        }
        .scrollBounceBehavior(.basedOnSize)
        .foregroundStyle(Theme.text)
        .tint(Theme.text)
        .background(Theme.background.ignoresSafeArea())
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Spacer()
                Button {
                    dismiss()
                } label: {
                    Text("Done")
                        .themeFont(.button)
                        .frame(minWidth: Theme.minTarget, minHeight: Theme.minTarget)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
            HeadingText(text: title, role: .sheetTitle)
                .dynamicTypeSize(...DynamicTypeSize.accessibility3)
        }
        .padding(.horizontal, Theme.pageMargin)
        .padding(.top, 20)
        .padding(.bottom, 28)
        .frame(maxWidth: .infinity, alignment: .leading)
        .foregroundStyle(Theme.color(.onSection))
        // Reaches far above the header, so pulling the sheet down shows no gap; it scrolls with
        // the header, so no colour is left over the text below.
        .background(Theme.section(section).padding(.top, -1000))
    }

    private func heading(_ text: String) -> some View {
        Text(text)
            .themeFont(.heading)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
    }

    @ViewBuilder
    private var reasons: some View {
        if content.paragraph != nil || content.notRecorded != nil {
            VStack(alignment: .leading, spacing: 10) {
                heading("Why you got this")
                if let paragraph = content.paragraph { Text(paragraph).themeFont(.body) }
                if let note = content.notRecorded {
                    Text(note).themeFont(.body).foregroundStyle(Theme.muted)
                }
            }
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    @ViewBuilder
    private var outlets: some View {
        if let title = content.outletsHeading {
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: 6) {
                    heading(title)
                    if let line = content.backedLine {
                        Text(line).themeFont(.body).foregroundStyle(Theme.muted)
                    }
                }
                .padding(.bottom, 4)
                ForEach(Array(content.outlets.enumerated()), id: \.offset) { index, outlet in
                    if index > 0 {
                        Theme.rule.frame(height: 1)
                    }
                    row(outlet)
                }
            }
        }
    }

    @ViewBuilder
    private func row(_ outlet: WhyContent.Outlet) -> some View {
        let name = Text(outlet.name).themeFont(.link).multilineTextAlignment(.leading)
        if let url = outlet.url {
            Link(destination: url) {
                HStack(spacing: 12) {
                    name
                    Spacer(minLength: 0)
                    Image(systemName: "arrow.up.right")
                        .font(.system(size: 18, weight: .semibold))
                        .accessibilityHidden(true)
                }
                .padding(.vertical, 8)
                .frame(minHeight: 60)
                .contentShape(Rectangle())
            }
            .accessibilityHint("Opens the article")
        } else {
            name
                .padding(.vertical, 8)
                .frame(maxWidth: .infinity, minHeight: 60, alignment: .leading)
        }
    }

    @ViewBuilder
    private var checked: some View {
        if let sentence = content.checked {
            Text(sentence)
                .themeFont(.body)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 20)
                .padding(.vertical, 18)
                .background(Theme.panel, in: RoundedRectangle(cornerRadius: 14))
        }
    }
}
