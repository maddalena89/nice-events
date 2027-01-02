import Foundation

/// One row of https://whatsonnice.com/events.json — the same file the website
/// reads, built nightly by the scraper. Every optional here is genuinely
/// missing on some events (see the field counts in the feed), so the UI must
/// cope with each one being absent.
struct Event: Codable, Identifiable, Hashable {
    let fingerprint: String
    let title: String
    let start: String          // yyyy-MM-dd, Nice time
    let town: String
    let category: String
    let source: String
    let slug: String
    let tags: [String]
    var end: String?
    var time: String?          // HH:mm, nil = all day / unknown
    var venue: String?
    var note: String?
    var url: String?
    var lat: Double?
    var lon: Double?
    var approx: Bool?          // dot sits on the town centre, not the venue
    var free: Bool?
    var online: Bool?
    var recurring: Bool?
    var dates: [String]?       // a stage run with explicit performance dates
    var showtimes: [String: [String]]?  // day -> times, when they differ by day
    /// Which place this is, decided by niceevents/venues.py at build time:
    /// "palaisnikaia|Nice". Four spellings of Palais Nikaïa used to make four
    /// venues out of one hall. nil means the venue field holds an address, a
    /// bus stop, "Online event" or the town's own name — and there is no venue
    /// page. Absent from any feed built before 30 Dec 2026.
    var venueKey: String?
    /// The street, which venues.py lifts out of the venue name so a phone row
    /// does not wrap. Without this the app shows less than the site does.
    var address: String?
    /// 1 when `note` is not the whole description: the text is in
    /// descriptions.json and d/<shard>.json, and Descriptions loads it.
    var more: Int?

    var id: String { fingerprint }

    var hasMore: Bool { (more ?? 0) > 0 }

    var lastDay: String { end ?? dates?.last ?? start }

    /// The site's rule: anything on for 5+ days lives under "Running now",
    /// shorter runs are listed once with a date range.
    var isLongRun: Bool {
        guard let s = Day.date(start), let e = Day.date(lastDay) else { return false }
        return Day.daysBetween(s, e) >= 5
    }

    /// The first day on or after `day` it is really on, and at what time.
    /// A play on the 24th and the 27th is not on the 25th.
    func next(from day: String) -> (day: String, time: String?) {
        if let shows = showtimes, let d = shows.keys.filter({ $0 >= day }).min() {
            return (d, shows[d]?.min() ?? time)
        }
        if let d = dates?.filter({ $0 >= day }).min() { return (d, time) }
        return (max(start, day), time)
    }

    /// A long run that doesn't say which days it plays: it might be dark tonight.
    var showDaysUnknown: Bool { isLongRun && showtimes == nil && dates == nil }

    /// Plays this evening (18:00 or later), and the listing says so.
    var hasShowTonight: Bool {
        let t = Day.today
        guard start <= t, lastDay >= t, !showDaysUnknown, next(from: t).day == t else { return false }
        return times(on: t).contains { $0 >= "18:00" }
    }

    /// Every start time the listing gives for a day it is on.
    func times(on day: String) -> [String] { (showtimes?[day] ?? [time].compactMap { $0 }).sorted() }

    var isApproximate: Bool { approx ?? false }
    var hasPlace: Bool { lat != nil && lon != nil && !(online ?? false) }

    /// "Opéra · Nice", or just "Nice" when that is all the listing says.
    var placeLine: String { [venue == town ? nil : venue, town].compactMap { $0 }.joined(separator: " · ") }

    var categoryName: String { Category.name(for: category) }

    /// Link that opens this event on the website (and is what we share).
    var siteURL: URL { URL(string: "https://whatsonnice.com/?e=\(slug)")! }

    var sourceURL: URL? { url.flatMap(URL.init(string:)) }

    /// Accent- and case-insensitive text the search box matches against.
    var searchText: String {
        [title, venue ?? "", town, note ?? "", categoryName]
            .joined(separator: " ")
            .folding(options: [.diacriticInsensitive, .caseInsensitive], locale: .init(identifier: "fr_FR"))
    }

    /// The start as a real moment in Nice, for calendars and reminders.
    var startDate: Date? {
        guard let day = Day.date(start) else { return nil }
        guard let t = time, t.count == 5,
              let h = Int(t.prefix(2)), let m = Int(t.suffix(2)) else { return day }
        return Day.calendar.date(bySettingHour: h, minute: m, second: 0, of: day)
    }
}

struct Feed: Codable {
    let generated: String
    let count: Int
    /// Absent from any feed cached before 30 Dec 2026, which is why
    /// VenueIndex can still build a list without it.
    var venues: [FeedVenue]?
    let events: [Event]
}

/// One row per place, as venues.py files it. The app does not work out which
/// listings belong together; it reads the answer.
struct FeedVenue: Codable, Hashable {
    let key: String
    let name: String
    let town: String
    let sort: String
}

/// Category keys as the scraper stores them, with the names the site shows.
/// Order matches the site's chip grid.
enum Category {
    static let all: [(key: String, name: String)] = [
        ("concert", "Concerts"),
        ("expo", "Exhibitions"),
        ("scene", "Stage & theatre"),
        ("danse", "Tango & dance"),
        ("visite", "Guided visits"),
        ("atelier", "Talks & workshops"),
        ("marche", "Brocantes & fêtes"),
        ("social", "Social & expat"),
        ("business", "Business, tech & AI"),
        ("sport", "Sport"),
        ("autre", "Clubs & other"),
    ]

    static func name(for key: String) -> String {
        all.first { $0.key == key }?.name ?? key.capitalized
    }

    static func symbol(for key: String) -> String {
        switch key {
        case "concert": "music.note"
        case "expo": "photo.artframe"
        case "scene": "theatermasks"
        case "danse": "figure.dance"
        case "visite": "figure.walk"
        case "atelier": "text.bubble"
        case "marche": "basket"
        case "social": "person.2"
        case "business": "briefcase"
        case "sport": "figure.run"
        default: "sparkles"
        }
    }
}

/// All day arithmetic happens in Nice time, whatever the phone is set to:
/// "tonight" means tonight on the Côte d'Azur.
enum Day {
    static let zone = TimeZone(identifier: "Europe/Paris")!

    static let calendar: Calendar = {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = zone
        c.firstWeekday = 2
        return c
    }()

    private static let isoFormatter: DateFormatter = {
        let f = DateFormatter()
        f.calendar = calendar
        f.timeZone = zone
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    /// Parsing "2026-11-12" is slow and the list asks for the same few hundred
    /// dates thousands of times per redraw, so each is parsed once and kept.
    /// (NSCache is safe to use from the background refresh too.)
    private static let parsed = NSCache<NSString, NSDate>()

    static func date(_ s: String) -> Date? {
        if let hit = parsed.object(forKey: s as NSString) { return hit as Date }
        guard let d = isoFormatter.date(from: s) else { return nil }
        parsed.setObject(d as NSDate, forKey: s as NSString)
        return d
    }
    static func string(_ d: Date) -> String { isoFormatter.string(from: d) }

    static var today: String { string(Date()) }
    static func offset(_ days: Int, from s: String = today) -> String {
        guard let d = date(s), let n = calendar.date(byAdding: .day, value: days, to: d) else { return s }
        return string(n)
    }

    static func daysBetween(_ a: Date, _ b: Date) -> Int {
        calendar.dateComponents([.day], from: calendar.startOfDay(for: a), to: calendar.startOfDay(for: b)).day ?? 0
    }

    static func weekday(_ s: String) -> Int { date(s).map { calendar.component(.weekday, from: $0) } ?? 0 }

    /// Saturday and Sunday of this weekend (Sunday alone if today is Sunday).
    static var weekend: ClosedRange<String> {
        let t = today
        switch weekday(t) {
        case 1: return t...t                                   // Sunday
        case 7: return t...offset(1)                           // Saturday
        default: let sat = offset(7 - weekday(t)); return sat...offset(1, from: sat)
        }
    }

    private static func formatter(_ template: String) -> DateFormatter {
        let f = DateFormatter()
        f.calendar = calendar
        f.timeZone = zone
        f.locale = Locale(identifier: "en_GB")
        f.setLocalizedDateFormatFromTemplate(template)
        return f
    }
    private static let short = formatter("EEE d MMM")
    private static let long = formatter("EEEE d MMMM")
    private static let dayMonth = formatter("d MMM")
    private static let weekdayOnly = formatter("EEE")
    private static let hourMinute = formatter("HH:mm")
    /// The time in Nice now, "19:45", to compare with an event's.
    static func clock(_ d: Date = Date()) -> String { hourMinute.string(from: d) }

    /// "Today", "Tomorrow", or "Sat 14 Nov".
    static func label(_ s: String, long useLong: Bool = false) -> String {
        if s == today { return "Today" }
        if s == offset(1) { return "Tomorrow" }
        guard let d = date(s) else { return s }
        return (useLong ? long : short).string(from: d)
    }

    /// `label` never says which year, which is fine in a list that stops at
    /// thirty days and wrong on a venue page: the Palais Nikaïa programme runs
    /// into 2028. Past about ten months out, say the year; nearer than that,
    /// keep the rows quiet.
    static func labelYear(_ s: String) -> String {
        s > offset(300) ? "\(label(s)) \(s.prefix(4))" : label(s)
    }

    /// "Thu 18 Dec" and "Thu", always in Nice time: `Date.formatted` would use
    /// the phone's zone and show the day before to anyone west of France.
    static func weekdayDate(_ s: String) -> String { date(s).map { short.string(from: $0) } ?? s }
    static func weekdayName(_ s: String) -> String { date(s).map { weekdayOnly.string(from: $0) } ?? "" }

    static func shortDate(_ s: String) -> String { date(s).map { dayMonth.string(from: $0) } ?? s }

    /// The date line for an event: "Today · 19:45", "12–14 Nov", "Until 27 Nov".
    static func line(for e: Event) -> String {
        let last = e.lastDay
        if last != e.start {
            if e.start <= today { return "Until \(shortDate(last))" }
            return "\(shortDate(e.start)) – \(shortDate(last))"
        }
        if let t = e.time { return "\(label(e.start)) · \(t)" }
        return label(e.start)
    }
}
