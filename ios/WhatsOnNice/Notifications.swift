import Foundation
import UserNotifications
import BackgroundTasks

enum FeedCache {
    static var file: URL {
        FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0].appendingPathComponent("events.json")
    }
}

/// All notifications are LOCAL: planned on the phone from the feed it already
/// has. No server, no account, no push token — nothing leaves the device.
enum Notifications {
    static let remindersKey = "notify.reminders"
    static let weekendKey = "notify.weekend"
    static let refreshTaskID = "com.whatsonnice.refresh"
    static let weekendID = "weekend-digest"

    private static var center: UNUserNotificationCenter { .current() }

    static var remindersOn: Bool { UserDefaults.standard.object(forKey: remindersKey) as? Bool ?? true }
    static var weekendOn: Bool { UserDefaults.standard.bool(forKey: weekendKey) }

    static func status() async -> UNAuthorizationStatus { await center.notificationSettings().authorizationStatus }

    @discardableResult
    static func requestPermission() async -> Bool {
        switch await status() {
        case .authorized, .provisional, .ephemeral: return true
        case .denied: return false
        default: return (try? await center.requestAuthorization(options: [.alert, .sound, .badge])) ?? false
        }
    }

    // MARK: reminders for saved events

    private static func reminderID(_ e: Event) -> String { "reminder-\(e.fingerprint)" }

    /// 2 hours before a timed event; 9:00 on the day for an all-day one.
    /// Nothing for long runs already under way — there's no moment to remind of.
    static func scheduleReminder(for e: Event) async {
        guard remindersOn, await requestPermission() else { return }
        guard let start = e.startDate else { return }
        let fire: Date
        if e.time != nil {
            fire = start.addingTimeInterval(-2 * 3600)
        } else {
            fire = Day.calendar.date(bySettingHour: 9, minute: 0, second: 0, of: start) ?? start
        }
        guard fire > Date() else { return }

        let content = UNMutableNotificationContent()
        content.title = e.title
        content.body = [e.time.map { "Today at \($0)" } ?? "Today", e.venue ?? e.town].joined(separator: " · ")
        content.sound = .default
        content.userInfo = ["slug": e.slug]
        let parts = Day.calendar.dateComponents(in: Day.zone, from: fire)
        let trigger = UNCalendarNotificationTrigger(
            dateMatching: DateComponents(timeZone: Day.zone, year: parts.year, month: parts.month,
                                         day: parts.day, hour: parts.hour, minute: parts.minute),
            repeats: false)
        try? await center.add(UNNotificationRequest(identifier: reminderID(e), content: content, trigger: trigger))
    }

    static func cancelReminder(for e: Event) {
        center.removePendingNotificationRequests(withIdentifiers: [reminderID(e)])
    }

    static func cancelAllReminders(_ events: [Event]) {
        center.removePendingNotificationRequests(withIdentifiers: events.map(reminderID))
    }

    // MARK: Friday "this weekend" note

    /// Plans (or replaces) one notification for the coming Friday at 10:00,
    /// built from the weekend's listings and what is saved. Re-run whenever either
    /// changes, so it always reflects the latest data the phone has.
    static func planWeekend(from events: [Event]) async {
        center.removePendingNotificationRequests(withIdentifiers: [weekendID])
        guard weekendOn, !events.isEmpty, await requestPermission() else { return }
        guard let friday = nextFriday10() else { return }

        // Written as of that Friday morning, from the same summary its page shows.
        guard let note = Weekend(events: events, saved: EventStore.readSaved(), now: friday).note else { return }
        let content = UNMutableNotificationContent()
        content.title = note.title
        content.body = note.body
        content.userInfo = ["page": "weekend"]
        content.sound = .default
        let parts = Day.calendar.dateComponents(in: Day.zone, from: friday)
        let trigger = UNCalendarNotificationTrigger(
            dateMatching: DateComponents(timeZone: Day.zone, year: parts.year, month: parts.month,
                                         day: parts.day, hour: 10, minute: 0),
            repeats: false)
        try? await center.add(UNNotificationRequest(identifier: weekendID, content: content, trigger: trigger))
    }

    private static func nextFriday10() -> Date? {
        let now = Date()
        var target = DateComponents()
        target.weekday = 6
        target.hour = 10
        target.minute = 0
        return Day.calendar.nextDate(after: now, matching: target, matchingPolicy: .nextTime)
    }

    // MARK: background refresh

    static func scheduleBackgroundRefresh() {
        let req = BGAppRefreshTaskRequest(identifier: refreshTaskID)
        req.earliestBeginDate = Date().addingTimeInterval(6 * 3600)
        try? BGTaskScheduler.shared.submit(req)
    }

    static func backgroundRefresh() async {
        guard let (data, resp) = try? await URLSession.shared.data(from: URL(string: "https://whatsonnice.com/events.json")!),
              (resp as? HTTPURLResponse)?.statusCode == 200,
              let feed = try? JSONDecoder().decode(Feed.self, from: data) else { return }
        try? data.write(to: FeedCache.file, options: .atomic)
        await WidgetBridge.publish(feed: data)
        await planWeekend(from: feed.events)
    }
}
