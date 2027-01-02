import Foundation
import EventKit

/// Saving an event also puts it in the phone's calendar, with an alert, so one
/// tap does both. Un-saving takes it back out, which is why this asks for full
/// calendar access: write-only access can add events but never find them again
/// to remove. The app only ever touches the events it created (ids kept below).
enum CalendarSync {
    static let key = "calendar.sync"
    private static let idsKey = "calendar.ids"
    private static let store = EKEventStore()

    static var isOn: Bool { UserDefaults.standard.object(forKey: key) as? Bool ?? true }

    private static var ids: [String: String] {
        get { UserDefaults.standard.dictionary(forKey: idsKey) as? [String: String] ?? [:] }
        set { UserDefaults.standard.set(newValue, forKey: idsKey) }
    }

    static var hasAccess: Bool { EKEventStore.authorizationStatus(for: .event) == .fullAccess }

    /// Adds the event; returns true if it's now in the calendar.
    @discardableResult
    static func add(_ e: Event) async -> Bool {
        guard isOn else { return false }
        if ids[e.fingerprint] != nil { return true }
        guard (try? await store.requestFullAccessToEvents()) == true else { return false }
        // The calendar entry carries the whole description, not the list's line.
        let text = await Descriptions.shared.text(for: e)
        if ids[e.fingerprint] != nil { return true }    // saved twice while that was on its way
        let ek = makeEvent(e, in: store, text: text)
        ek.calendar = store.defaultCalendarForNewEvents
        // Same timing as the app's own reminders: 2 h before, or 9:00 on the
        // day for all-day events (an all-day alarm counts from midnight).
        ek.alarms = [EKAlarm(relativeOffset: ek.isAllDay ? 9 * 3600 : -2 * 3600)]
        do {
            try store.save(ek, span: .thisEvent)
            if let id = ek.eventIdentifier { ids[e.fingerprint] = id }
            return true
        } catch {
            return false
        }
    }

    static func remove(_ e: Event) {
        guard let id = ids[e.fingerprint] else { return }
        if hasAccess, let ek = store.event(withIdentifier: id) { try? store.remove(ek, span: .thisEvent) }
        ids[e.fingerprint] = nil
    }

    static func isInCalendar(_ e: Event) -> Bool { ids[e.fingerprint] != nil }

    /// `text`: the whole description when it is at hand, in place of the list's line.
    static func makeEvent(_ event: Event, in store: EKEventStore, text: String? = nil) -> EKEvent {
        let ek = EKEvent(eventStore: store)
        ek.title = event.title
        ek.location = [event.venue, event.town].compactMap { $0 }.joined(separator: ", ")
        ek.url = event.sourceURL ?? event.siteURL
        ek.notes = [text ?? event.note, event.siteURL.absoluteString].compactMap { $0 }.joined(separator: "\n\n")
        ek.timeZone = Day.zone
        if let next = event.dates?.first(where: { $0 >= Day.today }), let day = Day.date(next) {
            // A stage run with set dates: the next performance, not the run.
            place(ek, day: day, time: event.time)
        } else if event.isLongRun, let last = Day.date(event.lastDay) {
            // An exhibition would otherwise cover every day for months. What is
            // worth remembering is when it closes.
            ek.title = "Last day: \(event.title)"
            place(ek, day: last, time: nil)
        } else if event.lastDay != event.start, let first = Day.date(event.start) {
            ek.isAllDay = true
            ek.startDate = first
            ek.endDate = Day.date(event.lastDay) ?? first
        } else {
            place(ek, day: Day.date(event.start) ?? Date(), time: event.time)
        }
        return ek
    }

    /// One sitting on one day: two hours from its start time, or all day.
    private static func place(_ ek: EKEvent, day: Date, time: String?) {
        if let t = time, t.count == 5, let h = Int(t.prefix(2)), let m = Int(t.suffix(2)),
           let start = Day.calendar.date(bySettingHour: h, minute: m, second: 0, of: day) {
            ek.startDate = start
            ek.endDate = start.addingTimeInterval(2 * 3600)
        } else {
            ek.isAllDay = true
            ek.startDate = day
            ek.endDate = day
        }
    }
}
