import SwiftUI

/// The sources-and-why sheet for one story chapter. Shows data already in the episode reply:
/// no network call, no player call.
struct SegmentWhyView: View {
    let title: String
    let content: WhyContent
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Group {
                  Section {
                      Text(title).themeFont(.heading)
                  }
                  Section("Why it was picked") {
                      ForEach(Array(content.reasons.enumerated()), id: \.offset) { _, reason in
                          Text(reason)
                      }
                      if let note = content.notRecorded {
                          Text(note).foregroundStyle(Theme.muted)
                      }
                  }
                  Section("Sources") {
                      if let line = content.sourcesLine { Text(line) }
                      ForEach(Array(content.outlets.enumerated()), id: \.offset) { _, outlet in
                          if let url = outlet.url {
                              Link(outlet.name, destination: url)
                          } else {
                              Text(outlet.name)
                          }
                      }
                  }
                }
                .themedRows()
            }
            .themedScreen()
            .navigationTitle("Sources and why")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
        }
    }
}
