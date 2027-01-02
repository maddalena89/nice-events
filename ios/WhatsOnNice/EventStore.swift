import SwiftUI

enum DateFilter: Hashable {
    case today, tomorrow, weekend, next30, any
    case day(String)
    /// A day picked on the calendar: everything from then on, not that day alone.
    case from(String)

    static let chips: [DateFilter] = [.today, .tomorrow, .weekend, .next30, .any]

    var title: String {
        switch self {
        case .today: "Today"
        case .tomorrow: "Tomorrow"
        case .weekend: "Weekend"
        case .next30: "30 days"
        case .any: "Any date"
        case .day(let d): Day.label(d)
        case .from(let d): "From \(Day.label(d))"
        }
    }

    var range: ClosedRange<String> {
        let t = Day.today
        switch self {
        case .today: return t...t
        case .tomorrow: let d = Day.offset(1); return d...d
        case .weekend: return Day.weekend
        case .next30: return t...Day.offset(30)
        case .any: return t...String("9999-12-31")
        case .day(let d): return d...d
        case .from(let d): return d...String("9999-12-31")
        }
    }
}

/// Several dates can be chosen at once and add up: Today and the weekend.
extension Set where Element == DateFilter {
    /// Tap one on or off. "30 days" and "Any" already hold the shorter ones, so
    /// they replace each other. Never empty: taking the last one off goes back
    /// to the next 30 days.
    mutating func toggle(_ f: DateFilter) {
        if f == .next30 || f == .any { self = [f]; return }
        // "From 5 Jan" holds every later day, so it stands alone too; its own
        // cross takes it off.
        if case .from = f { self = contains(f) ? [.next30] : [f]; return }
        if remove(f) == nil {
            subtract([.next30, .any])
            if let d = from { remove(.from(d)) }
            insert(f)
        }
        if isEmpty { self = [.next30] }
    }

    /// Days picked on the calendar.
    var days: [String] {
        get { compactMap { if case .day(let d) = $0 { d } else { nil } }.sorted() }
        set {
            subtract(days.map(DateFilter.day))
            if !newValue.isEmpty { subtract([.next30, .any]) }
            formUnion(newValue.map(DateFilter.day))
            if isEmpty { self = [.next30] }
        }
    }

    /// The day picked on the calendar, if one is.
    var from: String? {
        for f in self { if case .from(let d) = f { return d } }
        return nil
    }

    /// The stretches of days they cover, soonest first.
    var windows: [DateWindow] {
        map { DateWindow(range: $0.range) }
            .sorted { ($0.range.lowerBound, $0.range.upperBound) < ($1.range.lowerBound, $1.range.upperBound) }
    }
}

struct DateWindow {
    let range: ClosedRange<String>

    /// The first day in here the event is on; nil if it isn't.
    func day(of e: Event) -> String? {
        guard e.lastDay >= range.lowerBound else { return nil }
        let d = e.next(from: range.lowerBound).day
        return d <= range.upperBound ? d : nil
    }
}

struct DaySection: Identifiable {
    let day: String
    let events: [Event]
    var id: String { day }
}

/// Everything the app knows: the feed, the filters (same defaults as the site:
/// Nice ticked, next 30 days) and the saved events.
@MainActor
@Observable
final class EventStore {
    static let feedURL = URL(string: "https://whatsonnice.com/events.json")!

    private(set) var events: [Event] = []
    private(set) var generated: Date?
    private(set) var isLoading = false
    private(set) var loadError: String?
    private var searchKeys: [String: String] = [:]
    /// Places with a programme, grouped on the `venueKey` the feed ships.
    private(set) var venueIndex = VenueIndex.empty
    /// Towns with anything on in the next 30 days; the town reel only stops on these.
    private(set) var busyTowns: Set<String> = []
    /// Forecast mark per day ("sun", "rain"…) for the day headings.
    private(set) var weather: [String: String] = Weather.cached

    // Filters
    var dateFilters: Set<DateFilter> = [.next30]
    var towns: Set<String> = HomeTown.selection
    /// Any of these; empty means all of them.
    var categories: Set<String> = []
    var freeOnly = false
    var query = ""

    // Venues has its own search and sort: the feed's query searches listings,
    // and typing a place name there is not the same question.
    var venueSort: VenueSort = .count
    var venueQuery = ""
    /// Set by an event card asking for that place's programme; the screen reads
    /// it once and clears it.
    var openVenue: String?

    /// "Add an event" sheet, opened from wherever the + lives.
    var showAdd = false
    /// What the add sheet should start with, set when it is opened from a feed
    /// that found nothing: the town and the day the person was actually looking
    /// at. Read once by the sheet and cleared, so opening it from More later
    /// does not inherit a stale Menton.
    var addTown: String?
    var addDay: Date?

    /// Open the add sheet, optionally carrying the current view into it.
    func openAdd(town: String? = nil, day: Date? = nil) {
        addTown = town
        addDay = day
        showAdd = true
    }

    /// The single town the feed is filtered to, if there is exactly one.
    var soleTown: String? { towns.count == 1 ? towns.first : nil }

    /// The one day the feed is showing, when it is showing one. A weekend or
    /// the next thirty days is not one day, so those give nothing and the add
    /// sheet keeps its own default.
    var soleDay: Date? {
        guard dateFilters.count == 1 else { return nil }
        switch dateFilters.first! {
        case .today: return Day.date(Day.today)
        case .tomorrow: return Day.date(Day.offset(1))
        case .day(let iso): return Day.date(iso)
        default: return nil
        }
    }
    /// The weekend page, opened by the Friday note or from More.
    var showWeekend = false
    /// The introduction, replayed from More.
    var showWelcome = false

    // Navigation, so any screen can send you back to the list.
    enum Tab: Hashable { case feed, map, ongoing, saved, more }
    var tab: Tab = .feed
    /// The Places tab is the map and the venue list, one or the other.
    enum PlacesMode: Hashable { case map, list }
    var placesMode: PlacesMode = .map
    /// The map's own dates. It opens on today at every launch, whatever the
    /// list is set to: thirty days of pins is a wall, today's is an evening.
    var mapDates: Set<DateFilter> = [.today]
    var feedPath: [Event] = []
    /// Bumped to ask every open sheet to close.
    private(set) var closeSheets = 0 { didSet { showWeekend = false } }

    /// From an event page: every event in that category, on the list.
    /// Keeps the chosen towns; the date goes back to the default 30 days so
    /// "all the talks" isn't just today's two.
    func showCategory(_ key: String) {
        categories = [key]
        query = ""
        freeOnly = false
        dateFilters = [.next30]
        feedPath = []
        closeSheets += 1
        tab = .feed
    }

    // MARK: venues

    var isSearchingVenues: Bool {
        !venueQuery.trimmingCharacters(in: .whitespaces).isEmpty
    }

    /// The date chips deliberately do not apply here: a third of the places
    /// have nothing inside the next thirty days, and the question this view
    /// answers is "what is the programme at X", any date. The category chips
    /// and Free do apply, and a place left with nothing drops out rather than
    /// showing a zero. Search reaches past the chosen towns, as on the site —
    /// someone typing a name by hand means that place wherever it is.
    var venueList: [Venue] {
        let words = isSearchingVenues
            ? VenueIndex.fold(venueQuery).split(separator: " ").map(String.init) : []
        let list = venueIndex.venues.compactMap { v -> Venue? in
            if words.isEmpty {
                guard towns.isEmpty || towns.contains(v.town) else { return nil }
            } else {
                guard words.allSatisfy({ v.search.contains($0) }) else { return nil }
            }
            let kept = v.events.filter { e in
                if !inCategories(e) { return false }
                if freeOnly, e.free != true { return false }
                return true
            }
            guard !kept.isEmpty else { return nil }
            return Venue(id: v.id, name: v.name, town: v.town, sortKey: v.sortKey,
                         search: v.search, events: kept)
        }
        guard venueSort == .count else { return list }   // already A–Z from the build
        return list.sorted {
            $0.events.count != $1.events.count ? $0.events.count > $1.events.count
                : $0.sortKey.compare($1.sortKey, locale: Locale(identifier: "fr_FR")) == .orderedAscending
        }
    }

    /// The site's own sentence, word for word.
    var venueNote: String {
        let n = venueList.count
        let place = isSearchingVenues ? ""
            : towns.count == 1 ? " in \(towns.first!)"
            : towns.isEmpty ? "" : " in \(towns.count) towns"
        return "\(n) venue\(n == 1 ? "" : "s")\(place) with something coming up, any date."
    }

    /// From an event card: open that place's programme.
    func showVenue(_ id: String) {
        venueQuery = ""
        if let v = venueIndex.venue(id: id), !towns.isEmpty { towns = [v.town] }
        openVenue = id
        closeSheets += 1
        placesMode = .list
        tab = .map
    }

    /// A tap on a widget. Widgets always show the home town, so the list does too.
    func open(_ link: WidgetLink) {
        switch link {
        case .event(let slug): open(slug: slug)
        case .saved: closeSheets += 1; tab = .saved
        case .map: closeSheets += 1; mapDates = [.today]; placesMode = .map; tab = .map
        case .category(let key): towns = HomeTown.selection; showCategory(key)
        case .today, .tomorrow, .weekend:
            resetFilters()
            dateFilters = [link == .today ? .today : link == .tomorrow ? .tomorrow : .weekend]
            feedPath = []
            closeSheets += 1
            tab = .feed
        }
    }

    /// The Friday note: its page, over whatever was open.
    /// From the note it is simply there; from More it slides up.
    func openWeekend(sliding: Bool = false) {
        closeSheets += 1
        withAnimation(sliding ? .snappy(duration: 0.4) : nil) { showWeekend = true }
    }

    /// From the weekend page: all of Friday to Sunday on the list.
    func showWholeWeekend(in town: String?) {
        resetFilters()
        towns = town.map { [$0] } ?? []
        dateFilters = Set(Weekend.days(from: Day.today).map(DateFilter.day))
        feedPath = []
        closeSheets += 1
        tab = .feed
    }

    private var pendingSlug: String?

    /// From a notification: open that event's page on the list tab.
    func open(slug: String) {
        guard let e = events.first(where: { $0.slug == slug }) ?? saved.first(where: { $0.slug == slug }) else {
            // Tapped while the app was closed: the listings aren't in yet.
            // `apply` opens it when they are.
            pendingSlug = slug
            return
        }
        pendingSlug = nil
        closeSheets += 1
        tab = .feed
        feedPath = [e]
    }

    // Saved events are stored whole, so they survive the event leaving the feed.
    private(set) var saved: [Event] = []
    /// Bumped when a calendar add finishes, so "Saved · in Calendar" redraws.
    private(set) var calendarVersion = 0

    func isInCalendar(_ e: Event) -> Bool {
        _ = calendarVersion
        return CalendarSync.isInCalendar(e)
    }

    init() {
        saved = Self.readSaved()
        WidgetBridge.publish(saved: saved)
        // Read the stored listings off the main thread, so the first screen
        // appears at once instead of waiting on a 1.3 MB file.
        Task {
            let file = Self.cacheFile
            let data = await Task.detached(priority: .userInitiated) { try? Data(contentsOf: file) }.value
            if let data, events.isEmpty { apply(data) }
        }
    }

    // MARK: loading

    private static var cacheFile: URL { FeedCache.file }

    func refresh() async {
        isLoading = true
        // Not in the newest listings either: it's gone, so stop waiting for it.
        defer { isLoading = false; pendingSlug = nil }
        Task { if let w = await Weather.fetch() { weather = w } }
        do {
            var req = URLRequest(url: Self.feedURL)
            req.cachePolicy = .reloadRevalidatingCacheData
            let (data, resp) = try await URLSession.shared.data(for: req)
            guard (resp as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
            if apply(data) {
                try? data.write(to: Self.cacheFile, options: .atomic)
                await Descriptions.shared.forget()
                await WidgetBridge.publish(feed: data)
                loadError = nil
                await Notifications.planWeekend(from: events)
            }
        } catch {
            // Offline is normal on a phone: keep showing the cached feed.
            loadError = events.isEmpty ? "Couldn't load events. Check your connection and pull to retry." : nil
        }
    }

    @discardableResult
    private func apply(_ data: Data) -> Bool {
        guard let feed = try? JSONDecoder().decode(Feed.self, from: data) else { return false }
        events = feed.events
        generated = ISO8601DateFormatter().date(from: feed.generated)
        searchKeys = Dictionary(feed.events.map { ($0.id, $0.searchText) }, uniquingKeysWith: { a, _ in a })
        venueIndex = VenueIndex(feed)
        let t = Day.today, horizon = Day.offset(30)
        busyTowns = Set(feed.events.filter { $0.lastDay >= t && $0.start <= horizon }.map(\.town))
        if let slug = pendingSlug { open(slug: slug) }
        return true
    }

    // MARK: towns

    /// Top five towns by upcoming events, then every other town A–Z (the site's order).
    var townOptions: (top: [String], rest: [String]) {
        let today = Day.today
        var counts: [String: Int] = [:]
        for e in events where e.lastDay >= today { counts[e.town, default: 0] += 1 }
        let byCount = counts.sorted { $0.value != $1.value ? $0.value > $1.value : $0.key < $1.key }.map(\.key)
        let top = Array(byCount.prefix(5))
        let rest = byCount.dropFirst(5).sorted { $0.localizedStandardCompare($1) == .orderedAscending }
        return (top, rest)
    }

    /// The town the list opens on (nil: the whole coast). Remembered.
    func setHome(_ town: String?) {
        UserDefaults.standard.set(town ?? "", forKey: HomeTown.key)
        towns = HomeTown.selection
        WidgetBridge.publish(saved: saved)
    }
    func useHomeTown() { towns = HomeTown.selection }

    /// Short events still to come in the next 30 days, soonest first, whatever
    /// the filters say. For the welcome screen.
    func upcoming(in town: String?) -> [Event] {
        let t = Day.today, horizon = Day.offset(30), now = Date()
        return events.filter { e in
            guard !e.isLongRun, HomeTown.matches(e, town.map { [$0] } ?? []), e.start >= t, e.start <= horizon else { return false }
            if e.start == t, e.time != nil, let s = e.startDate, s < now { return false }
            return true
        }
        .sorted { ($0.start, $0.time ?? "99", $0.title) < ($1.start, $1.time ?? "99", $1.title) }
    }

    func longRuns(in town: String?) -> [Event] {
        let t = Day.today, horizon = Day.offset(30)
        return events.filter { $0.isLongRun && HomeTown.matches($0, town.map { [$0] } ?? []) && $0.start <= horizon && $0.lastDay >= t }
    }

    var townSummary: String {
        switch towns.count {
        case 0: "All towns"
        case 1: towns.first!
        default: "\(towns.sorted().first!) +\(towns.count - 1)"
        }
    }

    var activeFilterCount: Int { categories.count + (freeOnly ? 1 : 0) }

    func resetFilters() {
        dateFilters = [.next30]
        towns = HomeTown.selection
        categories = []
        freeOnly = false
        query = ""
    }

    // MARK: what to show

    var isSearching: Bool { !query.trimmingCharacters(in: .whitespaces).isEmpty }

    /// An event filed under several categories shows for any of them.
    private func inCategories(_ e: Event) -> Bool { categories.isEmpty || !categories.isDisjoint(with: e.tags) }

    private func matches(_ e: Event) -> Bool {
        if !inCategories(e) { return false }
        if freeOnly, e.free != true { return false }
        if isSearching {
            // Search deliberately ignores town and date: the page opens on
            // Nice + 30 days, and a scoped search looked broken.
            let words = query.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: .init(identifier: "fr_FR"))
                .split(separator: " ")
            let hay = searchKeys[e.id] ?? e.searchText
            return words.allSatisfy { hay.contains($0) }
        }
        return HomeTown.matches(e, towns)
    }

    private func windows(_ dates: Set<DateFilter>) -> [DateWindow] {
        isSearching ? [DateWindow(range: DateFilter.any.range)] : dates.windows
    }

    /// Exactly one day is showing, so a time says more than a date.
    var isOneDay: Bool { isOneDay(dateFilters) }
    func isOneDay(_ dates: Set<DateFilter>) -> Bool {
        let w = windows(dates)
        return w.allSatisfy { $0.range == w[0].range && $0.range.lowerBound == $0.range.upperBound }
    }

    /// The day an event is shown under with the dates chosen now.
    func day(of e: Event) -> String { day(of: e, in: dateFilters) }
    func day(of e: Event, in dates: Set<DateFilter>) -> String {
        let w = windows(dates)
        return w.lazy.compactMap { $0.day(of: e) }.first ?? e.next(from: w[0].range.lowerBound).day
    }

    /// One-off and short events, grouped under the day they appear on.
    ///
    /// A long run (an exhibition, a play on for weeks, a season) is on every
    /// day, and listing it on each one buries what is only on that day. It is
    /// listed twice: the day it opens and the day it closes, which the row
    /// marks in red. In between it lives on the Ongoing tab.
    var sections: [DaySection] { sections(for: dateFilters) }

    func sections(for dates: Set<DateFilter>) -> [DaySection] {
        let w = windows(dates), t = Day.today
        var byDay: [String: [Event]] = [:]
        for e in events where matches(e) {
            if e.isLongRun {
                // A search lists every run that matches under "Ongoing".
                if isSearching { continue }
                for d in Set([e.start, e.lastDay]) where d >= t && w.contains(where: { $0.range.contains(d) }) {
                    byDay[d, default: []].append(e)
                }
                continue
            }
            guard let day = w.lazy.compactMap({ $0.day(of: e) }).first else { continue }
            byDay[day, default: []].append(e)
        }
        return byDay.keys.sorted().map { day in
            DaySection(day: day, events: byDay[day]!.sorted {
                (time(of: $0, on: day) ?? "99", $0.title) < (time(of: $1, on: day) ?? "99", $1.title)
            })
        }
    }

    /// The time to show beside an event on that day.
    func time(of e: Event, on day: String) -> String? {
        e.next(from: day).time
    }

    /// Exhibitions, seasons and anything else on for 5+ days, on at some point
    /// in the dates chosen. For the map, a search, and a day with nothing else.
    var runningNow: [Event] { running(for: dateFilters) }

    func running(for dates: Set<DateFilter>) -> [Event] {
        let w = windows(dates)
        return events.filter { e in
            e.isLongRun && matches(e) && w.contains {
                e.start <= $0.range.upperBound && e.lastDay >= $0.range.lowerBound
            }
        }
        .sorted { ($0.lastDay, $0.title) < ($1.lastDay, $1.title) }
    }

    /// What the map shows: the day's own events first, then what is running,
    /// each once.
    var mapEvents: [Event] {
        var seen = Set<String>()
        return (sections(for: mapDates).flatMap(\.events) + running(for: mapDates))
            .filter { $0.hasPlace && seen.insert($0.id).inserted }
    }

    // MARK: ongoing

    struct RunGroup: Identifiable {
        let id: String
        let title: String
        let events: [Event]
    }

    /// The Ongoing tab: what is on today and was on yesterday, by kind, the
    /// ones closing soonest first. Towns apply; dates and categories do not,
    /// because the page is the answer to "what is running".
    var ongoing: [RunGroup] {
        let t = Day.today
        let runs = events.filter { $0.isLongRun && $0.lastDay >= t && HomeTown.matches($0, towns) }
        let on = runs.filter { $0.start <= t }.sorted { ($0.lastDay, $0.title) < ($1.lastDay, $1.title) }
        var byKind: [String: [Event]] = [:]
        for e in on { byKind[e.tags.first ?? "autre", default: []].append(e) }
        var out = Category.all.compactMap { c in
            byKind[c.key].map { RunGroup(id: c.key, title: c.name, events: $0) }
        }
        // Single screenings, not a run, but the cinémathèque's week is a
        // programme people follow like one.
        let week = Day.offset(7)
        for v in venueIndex.venues where v.search.contains("cinematheque") {
            guard let first = v.events.first, HomeTown.matches(first, towns) else { continue }
            let films = v.events.filter { $0.lastDay >= t && $0.start <= week }
            if !films.isEmpty { out.append(RunGroup(id: "cine|" + v.id, title: "\(v.name), this week", events: films)) }
        }
        let soon = runs.filter { $0.start > t && $0.start <= Day.offset(14) }
            .sorted { ($0.start, $0.title) < ($1.start, $1.title) }
        if !soon.isEmpty { out.append(RunGroup(id: "soon", title: "Opening soon", events: soon)) }
        return out
    }

    var ongoingCount: Int { ongoing.filter { $0.id != "soon" && !$0.id.hasPrefix("cine|") }.reduce(0) { $0 + $1.events.count } }

    /// Everything on the list in the order it is shown, for swiping through.
    var listed: [Event] {
        var seen = Set<String>()
        return (sections.flatMap(\.events) + runningNow).filter { seen.insert($0.id).inserted }
    }

    /// The rest of the programme where this one is on.
    func programme(of e: Event) -> [Event] { e.venueKey.flatMap { venueIndex.venue(id: $0)?.events } ?? [] }

    var visibleCount: Int { sections.reduce(0) { $0 + $1.events.count } }

    // MARK: saved

    nonisolated private static let savedKey = "saved.events.v1"

    func isSaved(_ e: Event) -> Bool { saved.contains { $0.id == e.id } }

    func toggleSaved(_ e: Event) {
        if let i = saved.firstIndex(where: { $0.id == e.id }) {
            saved.remove(at: i)
            Notifications.cancelReminder(for: e)
            CalendarSync.remove(e)
        } else {
            saved.append(e)
            // One tap: into the calendar with an alert. Only if that's off or
            // refused does the app schedule its own reminder (never both).
            Task {
                if await !CalendarSync.add(e) { await Notifications.scheduleReminder(for: e) }
                calendarVersion += 1
            }
        }
        persistSaved()
    }

    /// Saved events still to come, soonest first; past ones drop off.
    var upcomingSaved: [Event] {
        let t = Day.today
        return saved.filter { $0.lastDay >= t }.sorted { ($0.start, $0.time ?? "99") < ($1.start, $1.time ?? "99") }
    }

    private func persistSaved() {
        if let data = try? JSONEncoder().encode(saved) { UserDefaults.standard.set(data, forKey: Self.savedKey) }
        WidgetBridge.publish(saved: saved)
        // The Friday note is about what you like, so it follows the hearts.
        let all = events
        Task { await Notifications.planWeekend(from: all) }
    }

    nonisolated static func readSaved() -> [Event] {
        guard let data = UserDefaults.standard.data(forKey: savedKey) else { return [] }
        return (try? JSONDecoder().decode([Event].self, from: data)) ?? []
    }
}
