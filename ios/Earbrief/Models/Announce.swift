// What VoiceOver is told when something changes away from where its focus is. A model takes it as a
// value so that a test can hear it.
import SwiftUI

typealias Announce = @MainActor (String) -> Void

enum Announcer {
    @MainActor static func post(_ sentence: String) {
        AccessibilityNotification.Announcement(sentence).post()
    }
}
