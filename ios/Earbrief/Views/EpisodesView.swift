// The Earlier tab (EAR-B50, docs/specs/ios-app.md): every episode Today is not showing, in weeks,
// each with its strip of section colours.
import SwiftUI

struct EpisodesView: View {
    let model: EpisodesModel
    let services: PlayerServices
    let me: Me

    var body: some View {
        let today = model.today(me: me, now: services.now())
        let listed = model.earlier(today: today, onPhone: services.saved.isOnPhone)
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                ScreenHeading(text: "Earlier").padding(.bottom, 14)
                if let message = model.message {
                    Text(message)
                        .themeFont(.body)
                        .foregroundStyle(Theme.danger)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.bottom, 14)
                }
                if listed.isEmpty {
                    if model.hasList {
                        Text("No earlier episodes yet.").themeFont(.body)
                    } else if model.message == nil {
                        ProgressView().frame(maxWidth: .infinity)
                    }
                }
                ForEach(DayWords.weeks(listed, today: today), id: \.title) { week in
                    heading(week)
                    ForEach(week.episodes, id: \.id) { episode in
                        row(episode, today: today)
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, Theme.pageMargin)
            .padding(.top, 12)
            .padding(.bottom, 20)
        }
        .refreshable { await model.load() }
        .clipped()
        .background(Theme.background.ignoresSafeArea())
        .foregroundStyle(Theme.text)
        .toolbar(.hidden, for: .navigationBar)
        .task { await model.load() }
    }

    @ViewBuilder private func heading(_ week: DayWords.Week) -> some View {
        if week.isThisWeek {
            Color.clear
                .frame(height: 1)
                .accessibilityElement()
                .accessibilityLabel(week.title)
                .accessibilityAddTraits(.isHeader)
        } else {
            Text(week.title)
                .themeFont(.heading)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, 12)
                .padding(.bottom, 4)
                .accessibilityAddTraits(.isHeader)
        }
    }

    private func row(_ episode: Episode, today: String) -> some View {
        let onPhone = services.saved.isOnPhone(episode.id)
        let blocks = StoryBlock.from(episode)
        return Button { services.open(episodeID: episode.id) } label: {
            VStack(alignment: .leading, spacing: 10) {
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        day(episode)
                        length(episode)
                        Spacer()
                        if onPhone { phone }
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        day(episode)
                        length(episode)
                        if onPhone { phone }
                    }
                }
                if !blocks.isEmpty { SectionStrip(blocks: blocks, height: 26) }
            }
            .frame(maxWidth: .infinity, minHeight: 92, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(
            CountWords.rowLabel(
                date: episode.date, seconds: episode.durationSeconds, onPhone: onPhone, today: today))
    }

    private func day(_ episode: Episode) -> some View {
        Text(DayWords.weekday(episode.date)).themeFont(.story)
    }

    @ViewBuilder private func length(_ episode: Episode) -> some View {
        if let minutes = CountWords.minutes(episode.durationSeconds) {
            Text(minutes).themeFont(.time).foregroundStyle(Theme.faint)
        }
    }

    private var phone: some View { Text("On this phone").themeFont(.time) }
}
