// The rules of the Today and Earlier tabs (EAR-B50, docs/specs/ios-app.md, "Today and Earlier"),
// as pure functions: which screen, the day headings, the count lines, the week groups and the
// heights of the story blocks.
import Foundation

/// Which screen Today shows.
enum TodayState: Equatable {
    case loading
    /// The newest episode. `note` replaces the count line when it is shown from the saved copy.
    case episode(Episode, note: String?)
    /// `card` is the newest episode on this phone, offered instead.
    case missed(String, card: Episode?)
    case making
    case offline(Offline, card: Episode?)

    struct Offline: Equatable {
        let title: String
        let text: String
    }

    static let missedTitle = "No episode today"
    static func missedText(_ date: String, today: String) -> String {
        "\(DayWords.heading(date, today: today)) couldn’t be made. You don’t need to do anything."
    }

    static let savedNote = "This episode is saved on this phone."
    static let offlineNote = "You’re offline. This episode is saved on this phone."

    /// In the spec's order. `today` is the date in the listener's zone; `onPhone` says whether an
    /// episode can be played with no network.
    static func make(
        hasList: Bool, episodes: [Episode], missed: String?, failure: APIError?, hasNetwork: Bool,
        today: String, onPhone: (Int) -> Bool
    ) -> TodayState {
        let kept = episodes.first { onPhone($0.id) }
        if let failure {
            if let newest = episodes.first, newest.date == today, onPhone(newest.id) {
                return .episode(newest, note: hasNetwork ? savedNote : offlineNote)
            }
            return .offline(offline(failure, hasNetwork: hasNetwork, newest: episodes.first, today: today,
                                    onPhone: onPhone), card: kept)
        }
        guard hasList else { return .loading }
        // A missed day saved earlier says nothing about today.
        if let missed, missed >= today { return .missed(missed, card: kept) }
        if let newest = episodes.first { return .episode(newest, note: nil) }
        return .making
    }

    private static func offline(
        _ failure: APIError, hasNetwork: Bool, newest: Episode?, today: String, onPhone: (Int) -> Bool
    ) -> Offline {
        if hasNetwork && !failure.isUnreachable {
            return Offline(title: "Something went wrong", text: "Try again in a minute.")
        }
        let title = hasNetwork ? "Can’t reach Earbrief" : "You’re offline"
        if hasNetwork { return Offline(title: title, text: "Try again in a minute.") }
        // An episode that is on the phone is never called missing from it.
        if let newest, !onPhone(newest.id) {
            let heading = DayWords.heading(newest.date, today: today)
            return Offline(
                title: title,
                text: "\(heading) isn’t on this phone yet. Connect to the internet to get it.")
        }
        return Offline(title: title, text: "Connect to the internet to get your episode.")
    }
}

/// Days as the screens word them. Dates are the API's "YYYY-MM-DD"; none is ever shown as it is.
enum DayWords {
    /// The date now in the listener's zone.
    static func today(_ now: Date, timeZone: String) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: timeZone) ?? .current
        let parts = calendar.dateComponents([.year, .month, .day], from: now)
        return String(format: "%04d-%02d-%02d", parts.year ?? 0, parts.month ?? 0, parts.day ?? 0)
    }

    private static var utc: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return calendar
    }

    static func date(_ text: String) -> Date? {
        let parts = text.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return nil }
        return utc.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2]))
    }

    private static func format(_ date: Date, _ pattern: String) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = utc
        formatter.timeZone = utc.timeZone
        formatter.dateFormat = pattern
        return formatter.string(from: date)
    }

    private static func year(_ date: Date) -> Int { utc.component(.year, from: date) }

    private static func daysBetween(_ from: Date, _ to: Date) -> Int {
        utc.dateComponents([.day], from: from, to: to).day ?? 0
    }

    /// Whether the date is from today back to six days ago, so its weekday names it.
    private static func isRecent(_ day: Date, _ today: Date) -> Bool {
        (0...6).contains(daysBetween(day, today))
    }

    /// "Thursday’s episode", or "Episode for December 3" with the year when it differs.
    static func heading(_ text: String, today: String) -> String {
        guard let day = date(text), let now = date(today) else { return "Episode" }
        if isRecent(day, now) { return "\(format(day, "EEEE"))’s episode" }
        return "Episode for \(longDate(day, now))"
    }

    private static func longDate(_ day: Date, _ today: Date) -> String {
        format(day, year(day) == year(today) ? "MMMM d" : "MMMM d, yyyy")
    }

    /// The round button's label.
    static func playLabel(_ text: String, today: String) -> String {
        let heading = heading(text, today: today)
        return "Play " + (heading.hasPrefix("Episode") ? "e" + heading.dropFirst() : heading)
    }

    /// The card's button: "Play Wednesday’s", or "Play" when the heading has no weekday.
    static func shortPlayLabel(_ text: String, today: String) -> String {
        guard let day = date(text), let now = date(today), isRecent(day, now) else { return "Play" }
        return "Play \(format(day, "EEEE"))’s"
    }

    static func weekday(_ text: String) -> String { date(text).map { format($0, "EEEE") } ?? "Episode" }

    /// "Sunday, December 20", with the year when it differs.
    static func spokenDay(_ text: String, today: String) -> String {
        guard let day = date(text), let now = date(today) else { return "Episode" }
        return "\(format(day, "EEEE")), \(longDate(day, now))"
    }

    struct Week: Equatable {
        let title: String
        /// "This week" is a heading only VoiceOver finds.
        let isThisWeek: Bool
        var episodes: [Episode]
    }

    /// The Monday of the date's week.
    private static func monday(_ day: Date) -> Date {
        let back = (utc.component(.weekday, from: day) + 5) % 7
        return utc.date(byAdding: .day, value: -back, to: day) ?? day
    }

    /// Weeks starting on Monday, in the list's order.
    static func weeks(_ episodes: [Episode], today: String) -> [Week] {
        guard let now = date(today) else { return [] }
        var weeks: [Week] = []
        for episode in episodes {
            let start = monday(date(episode.date) ?? now)
            let back = daysBetween(start, monday(now)) / 7
            let title: String =
                back <= 0 ? "This week" : back == 1 ? "Last week" : "Week of \(longDate(start, now))"
            if weeks.last?.title == title {
                weeks[weeks.count - 1].episodes.append(episode)
            } else {
                weeks.append(Week(title: title, isThisWeek: back <= 0, episodes: [episode]))
            }
        }
        return weeks
    }
}

/// The counts and lengths as the screens word them.
enum CountWords {
    private static let small = [
        "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
    ]

    private static func unit(_ count: Int, _ name: String) -> String {
        "\(count) \(name)\(count == 1 ? "" : "s")"
    }

    /// "6 minutes": rounded, at least 1.
    static func minutes(_ seconds: Int?) -> String? {
        guard let seconds, seconds > 0 else { return nil }
        return unit(max(1, Int((Double(seconds) / 60).rounded())), "minute")
    }

    /// "Six stories in 6 minutes"; a missing number leaves its half out.
    static func line(stories: Int?, seconds: Int?) -> String? {
        var words: String?
        if let stories, stories > 0 {
            let number = stories <= small.count ? small[stories - 1] : String(stories)
            words = "\(number) \(stories == 1 ? "story" : "stories")"
        }
        switch (words, minutes(seconds)) {
        case (let words?, let minutes?): return "\(words) in \(minutes)"
        case (let words?, nil): return words
        case (nil, let minutes): return minutes
        }
    }

    /// "two": words to ten, then figures.
    static func number(_ count: Int) -> String {
        (1...small.count).contains(count) ? small[count - 1].lowercased() : String(count)
    }

    /// "1 minute 14 seconds".
    static func spokenLength(_ seconds: Double) -> String {
        let total = max(0, Int(seconds.rounded()))
        var parts: [String] = []
        if total >= 60 { parts.append(unit(total / 60, "minute")) }
        if total % 60 > 0 || total < 60 { parts.append(unit(total % 60, "second")) }
        return parts.joined(separator: " ")
    }

    /// "6 minutes, saved on this phone".
    static func savedLine(seconds: Int?) -> String {
        minutes(seconds).map { "\($0), saved on this phone" } ?? "Saved on this phone"
    }

    /// An Earlier row, read as one.
    static func rowLabel(date: String, seconds: Int?, onPhone: Bool, today: String) -> String {
        [DayWords.spokenDay(date, today: today), minutes(seconds), onPhone ? "on this phone" : nil]
            .compactMap { $0 }.joined(separator: ", ")
    }
}

/// One story as a block or a piece of a strip.
struct StoryBlock: Equatable {
    /// Nil when only the list's `stories` are known.
    let segmentID: Int?
    let title: String?
    let section: SectionTag?
    let seconds: Double

    /// The segments that are stories, from the details.
    static func from(_ detail: EpisodeDetail) -> [StoryBlock] {
        detail.segments.compactMap { segment in
            guard let id = segment.segmentID else { return nil }
            return StoryBlock(
                segmentID: id, title: segment.title, section: segment.section,
                seconds: segment.end - segment.start)
        }
    }

    static func from(_ episode: Episode) -> [StoryBlock] {
        (episode.stories ?? []).map {
            StoryBlock(segmentID: nil, title: nil, section: $0.section, seconds: $0.durationSeconds)
        }
    }

    var spokenLabel: String {
        [title, section?.label, CountWords.spokenLength(seconds)].compactMap { $0 }
            .joined(separator: ", ")
    }

    /// Shares `total` out by weight, giving none less than its minimum. When the minimums do not
    /// fit, each gets its minimum and the page scrolls.
    static func heights(weights: [Double], minimums: [Double], total: Double) -> [Double] {
        var heights = minimums
        guard weights.count == minimums.count, minimums.reduce(0, +) < total else { return heights }
        var free = Set(weights.indices)
        var left = total
        while !free.isEmpty {
            let sum = free.reduce(0) { $0 + max(weights[$1], 0) }
            let share = { (i: Int) in sum > 0 ? left * max(weights[i], 0) / sum : left / Double(free.count) }
            let small = free.filter { share($0) < minimums[$0] }
            if small.isEmpty {
                for i in free { heights[i] = share(i) }
                break
            }
            for i in small {
                left -= minimums[i]
                free.remove(i)
            }
        }
        return heights
    }
}
