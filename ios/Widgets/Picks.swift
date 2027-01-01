import Foundation

/// One event as a widget shows it, worked out for one moment: iOS draws
/// widgets hours ahead, so nothing here may ask what time it is now.
struct WidgetItem: Identifiable, Equatable {
    let id: String
    let slug: String
    let title: String
    let day: String        // the day to show: next date, or closing day if `until`
    let time: String?
    let place: String
    let until: Bool        // a long run already under way
    let today: String

    var url: URL { WidgetLink.event(slug).url }

    /// "Today 21:00", "Sat 21:00", "Sat 16 Jan", "Until 5 Jan".
    var when: String {
        if until { return day == today ? "Last day" : "Until \(Day.shortDate(day))" }
        let near = day < Day.offset(7, from: today)
        let name = day == today ? "Today" : near ? Day.weekdayName(day) : Day.shortDate(day)
        return [name, time].compactMap { $0 }.joined(separator: " ")
    }
    var weekday: String {
        if until { return day == today ? "Last day" : "Until" }
        return day == today ? "Today" : day == Day.offset(1, from: today) ? "Tomorrow" : Day.weekdayName(day)
    }
    var number: String { String(Int(day.suffix(2)) ?? 0) }
    var month: String { String(Day.shortDate(day).split(separator: " ").last ?? "") }
    var detail: String { [until ? nil : time, place].compactMap { $0 }.joined(separator: " · ") }
}

struct WeekendDay: Identifiable, Equatable {
    let day: String
    let count: Int
    /// Best mix first: one of each kind, then a second of each.
    let items: [WidgetItem]
    var id: String { day }
    var name: String { Day.weekdayName(day) }
    var number: String { String(Int(day.suffix(2)) ?? 0) }

    func top(_ n: Int) -> [WidgetItem] {
        items.prefix(n).sorted { ($0.time ?? "99", $0.title) < ($1.time ?? "99", $1.title) }
    }
}

struct Weekend: Equatable {
    var isNext = false
    var count = 0
    var days: [WeekendDay] = []
}

struct TodayPicks: Equatable {
    let isTomorrow: Bool
    let day: WeekendDay
}

enum Picks {
    /// The next time it's on that isn't already over: `grace` hours after the
    /// start it makes way for the next event.
    private static func next(_ e: Event, now: Date, grace: Double) -> (day: String, time: String?)? {
        let today = Day.string(now)
        guard e.lastDay >= today else { return nil }
        var n = e.next(from: today)
        if n.day == today, isOver(n.time, now: now, grace: grace) { n = e.next(from: Day.offset(1, from: today)) }
        return n.day <= e.lastDay ? n : nil
    }

    private static func isOver(_ time: String?, now: Date, grace: Double) -> Bool {
        guard let time, time.count == 5, let h = Int(time.prefix(2)), let m = Int(time.suffix(2)),
              let start = Day.calendar.date(bySettingHour: h, minute: m, second: 0, of: now) else { return false }
        return start.addingTimeInterval(grace * 3600) <= now
    }

    private static func item(_ e: Event, _ n: (day: String, time: String?), today: String, until: Bool = false) -> WidgetItem {
        WidgetItem(id: e.id, slug: e.slug, title: e.title, day: n.day, time: n.time,
                   place: e.venue ?? e.town, until: until, today: today)
    }

    private static func soonest(_ a: WidgetItem, _ b: WidgetItem) -> Bool {
        (a.day, a.time ?? "99", a.title) < (b.day, b.time ?? "99", b.title)
    }

    /// Dated events, and long runs by the day they close. A run with its own
    /// performance dates counts as dated: the next show is what matters.
    private static func split(_ events: [Event], now: Date, grace: Double) -> (dated: [WidgetItem], running: [WidgetItem]) {
        let today = Day.string(now)
        var dated: [WidgetItem] = [], running: [WidgetItem] = []
        for e in events {
            guard let n = next(e, now: now, grace: grace) ?? (e.showDaysUnknown && e.lastDay >= today ? (today, nil) : nil) else { continue }
            if e.showDaysUnknown, e.start <= today {
                running.append(item(e, (e.lastDay, nil), today: today, until: true))
            } else {
                dated.append(item(e, n, today: today))
            }
        }
        return (dated.sorted(by: soonest), running.sorted(by: soonest))
    }

    static func saved(_ events: [Event], now: Date) -> [WidgetItem] {
        let s = split(events, now: now, grace: 2)
        return s.dated + s.running
    }

    static func category(_ key: String, _ events: [Event], town: String, now: Date) -> [WidgetItem] {
        let today = Day.string(now), horizon = Day.offset(30, from: today)
        let towns: Set<String> = town.isEmpty ? [] : [town]
        let s = split(events.filter { $0.tags.contains(key) && $0.lastDay >= today && $0.start <= horizon && HomeTown.matches($0, towns) },
                      now: now, grace: 0.5)
        // Exhibitions run for weeks: what closes soonest is the useful order.
        return key == "expo" ? s.running + s.dated : s.dated + s.running
    }

    private static let order = ["concert", "scene", "marche", "danse", "expo", "visite", "sport", "atelier", "autre", "social", "business"]

    /// One of each kind, then a second of each, so it isn't three milongas.
    private static func mix(_ byKind: [String: [WidgetItem]]) -> [WidgetItem] {
        byKind.flatMap { kind, items in
            items.sorted(by: soonest).enumerated().map { (round: $0.offset, kind: order.firstIndex(of: kind) ?? 99, item: $0.element) }
        }.sorted { ($0.round, $0.kind) < ($1.round, $1.kind) }.map(\.item)
    }

    /// Still to come today, or tomorrow once everything today has started.
    static func today(_ events: [Event], town: String, now: Date) -> TodayPicks {
        let today = Day.string(now)
        let left = oneDay(today, events, town: town, now: now)
        if left.count > 0 { return TodayPicks(isTomorrow: false, day: left) }
        let next = oneDay(Day.offset(1, from: today), events, town: town, now: now)
        return next.count > 0 ? TodayPicks(isTomorrow: true, day: next) : TodayPicks(isTomorrow: false, day: left)
    }

    /// As the app's Today: dated events, and long runs that play that evening.
    private static func oneDay(_ day: String, _ events: [Event], town: String, now: Date) -> WeekendDay {
        let today = Day.string(now), towns: Set<String> = town.isEmpty ? [] : [town]
        var byKind: [String: [WidgetItem]] = [:], count = 0
        for e in events where e.start <= day && e.lastDay >= day && HomeTown.matches(e, towns) && e.next(from: day).day == day {
            let times = e.times(on: day)
            if e.isLongRun, e.showDaysUnknown || !times.contains(where: { $0 >= "18:00" }) { continue }
            let time = times.first { !(day == today && isOver($0, now: now, grace: 0.25)) }
            // All started; or no time given, and the day is as good as done.
            if time == nil, !times.isEmpty || (day == today && isOver("18:00", now: now, grace: 0)) { continue }
            count += 1
            byKind[e.category, default: []].append(item(e, (day, time), today: today))
        }
        return WeekendDay(day: day, count: count, items: mix(byKind))
    }

    static func weekend(_ events: [Event], town: String, now: Date) -> Weekend {
        let today = Day.string(now), weekday = Day.weekday(today)
        let sat = Day.offset(weekday == 1 ? -1 : 7 - weekday, from: today)
        let this = weekend([sat, Day.offset(1, from: sat)].filter { $0 >= today }, events, town: town, now: now)
        // Sunday night, everything done: look ahead instead of going blank.
        guard weekday == 1, this.count == 0 else { return this }
        var following = weekend([Day.offset(7, from: sat), Day.offset(8, from: sat)], events, town: town, now: now)
        following.isNext = true
        return following
    }

    private static func weekend(_ days: [String], _ events: [Event], town: String, now: Date) -> Weekend {
        let today = Day.string(now), towns: Set<String> = town.isEmpty ? [] : [town]
        let pool = events.filter { !$0.isLongRun && $0.lastDay >= days[0] && $0.start <= days[days.count - 1] && HomeTown.matches($0, towns) }
        var seen = Set<String>(), out = Weekend()
        for day in days {
            var byKind: [String: [WidgetItem]] = [:], count = 0
            for e in pool where e.lastDay >= day {
                let n = e.next(from: day)
                guard n.day == day, !(day == today && isOver(n.time, now: now, grace: 0.5)) else { continue }
                count += 1
                // On both days: suggest it once, count it once.
                if seen.insert(e.id).inserted { byKind[e.category, default: []].append(item(e, n, today: today)) }
            }
            out.days.append(WeekendDay(day: day, count: count, items: mix(byKind)))
        }
        out.count = seen.count
        return out
    }
}
