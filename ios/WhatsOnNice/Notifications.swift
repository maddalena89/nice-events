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
    private static let weekendID = "weekend-digest"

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
    /// built from the weekend's listings in the reader's town. Re-run whenever the feed
    /// changes, so it always reflects the latest data the phone has.
    static func planWeekend(from events: [Event]) async {
        center.removePendingNotificationRequests(withIdentifiers: [weekendID])
        guard weekendOn, !events.isEmpty, await requestPermission() else { return }
        guard let friday = nextFriday10() else { return }

        let fri = Day.string(friday)
        let sat = Day.offset(1, from: fri), sun = Day.offset(2, from: fri)
        let picks = weekendPicks(from: events, days: sat...sun)
        guard !picks.isEmpty else { return }

        let content = UNMutableNotificationContent()
        content.title = weekendTitle
        content.body = digestBody(picks)
        content.sound = .default
        let parts = Day.calendar.dateComponents(in: Day.zone, from: friday)
        let trigger = UNCalendarNotificationTrigger(
            dateMatching: DateComponents(timeZone: Day.zone, year: parts.year, month: parts.month,
                                         day: parts.day, hour: 10, minute: 0),
            repeats: false)
        try? await center.add(UNNotificationRequest(identifier: weekendID, content: content, trigger: trigger))
    }

    static var weekendTitle: String {
        HomeTown.name.isEmpty ? "This weekend on the coast" : "This weekend in \(HomeTown.name)"
    }

    static func weekendPicks(from events: [Event], days: ClosedRange<String>) -> [Event] {
        let towns = HomeTown.selection
        return events.filter { HomeTown.matches($0, towns) && !$0.isLongRun && days.contains($0.start) }
    }

    /// "42 things on, including Jazz at X (Sat 21:00), a brocante in Y and Z."
    /// One pick per category, in a fixed order, so the note isn't three milongas.
    static func digestBody(_ events: [Event]) -> String {
        let order = ["concert", "scene", "expo", "marche", "danse", "visite", "sport", "social", "atelier"]
        var chosen: [Event] = []
        for cat in order where chosen.count < 3 {
            let pool = events.filter { $0.category == cat }.sorted { ($0.start, $0.time ?? "99") < ($1.start, $1.time ?? "99") }
            if let first = pool.first(where: { $0.time != nil }) ?? pool.first { chosen.append(first) }
        }
        let names = chosen.map { e -> String in
            let day = Day.weekdayName(e.start)
            return "\(e.title) (\(day)\(e.time.map { " \($0)" } ?? ""))"
        }
        let list = names.count > 1 ? names.dropLast().joined(separator: ", ") + " and " + names.last! : names.first ?? ""
        let total = events.count == 1 ? "1 thing on" : "\(events.count) things on"
        return total + (events.count > chosen.count ? ", including " : ": ") + list + "."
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
