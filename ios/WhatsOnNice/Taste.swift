import Foundation

/// What someone likes, learned on the phone from the events they have saved.
///
/// A small naive Bayes model: for every trait (a category, a place, a time of
/// day, a word) it compares how often it turns up among the saved events with
/// how often it turns up in the listings at all. Saving three guided visits
/// says little when a third of the listings are guided visits; saving three
/// tangos says a lot. It is relearned from the saved list each time, in
/// memory: nothing extra is stored and nothing leaves the phone.
struct Taste {
    private var weights: [String: Double] = [:]
    private var seen: [String: Int] = [:]
    /// Categories saved twice, or the main one of a saved event. Side labels
    /// don't count alone: a capoeira class filed under workshops too says
    /// nothing about repair cafés.
    private var kinds: Set<String> = []
    private let saved: [Event]

    var isEmpty: Bool { saved.isEmpty }

    /// How many imaginary "average" saves to start from, so one heart is a
    /// hint and not a personality.
    private static let caution = 3.0

    init(saved: [Event], listings: [Event]) {
        self.saved = saved
        guard !saved.isEmpty else { return }
        for e in saved { for t in Self.traits(e) { seen[t, default: 0] += 1 } }
        kinds = Set(saved.map(\.category)).union(Category.all.map(\.key).filter { seen["kind:" + $0, default: 0] > 1 })
        var common: [String: Int] = [:]
        for e in listings { for t in Self.traits(e) where seen[t] != nil || t.hasPrefix("kind:") { common[t, default: 0] += 1 } }
        let n = Double(saved.count), all = Double(listings.count)
        for t in Set(seen.keys).union(common.keys) {
            let hits = seen[t] ?? 0
            // One shared word is a coincidence.
            if t.hasPrefix("word:"), hits < 2 { continue }
            let usual = (Double(common[t] ?? 0) + 1) / (all + 2)
            let mine = (Double(hits) + Self.caution * usual) / (n + Self.caution)
            weights[t] = min(2, max(-1, log(mine / usual)))
        }
    }

    func score(_ e: Event) -> Double {
        guard !isEmpty else { return 0 }
        let t = Self.traits(e)
        func best(_ prefix: String) -> Double { t.filter { $0.hasPrefix(prefix) }.compactMap { weights[$0] }.max() ?? 0 }
        return best("kind:") + best("place:") + 0.4 * best("when:") + 0.3 * best("free") + 0.5 * best("word:")
    }

    /// Close enough to something they saved to say so out loud.
    func likes(_ e: Event) -> Bool {
        Self.traits(e).contains { t in
            guard let w = weights[t], seen[t] != nil else { return false }
            return t.hasPrefix("place:") || (t.hasPrefix("kind:") && kinds.contains(String(t.dropFirst(5))) && w > 0.25)
        } && score(e) > 0.25
    }

    /// Why it was picked, in words that can be checked against the Saved list.
    func reason(_ e: Event) -> String? {
        guard likes(e) else { return nil }
        if let key = e.venueKey, seen["place:" + key] != nil, let v = e.venue { return "You've saved something at \(v) before" }
        let kind = Set(e.tags + [e.category]).filter(kinds.contains).sorted().max { (weights["kind:" + $0] ?? 0) < (weights["kind:" + $1] ?? 0) }
        guard let kind else { return nil }
        let like = saved.filter { $0.category == kind || $0.tags.contains(kind) }
        if like.count == 1 || kind == "autre" { return like.last.map { "\(Category.name(for: kind)), like “\($0.title)”" } }
        let name = Category.name(for: kind).lowercased().replacingOccurrences(of: " ai", with: " AI")
        return "Because you save \(name)"
    }

    static func traits(_ e: Event) -> Set<String> {
        var t = Set(e.tags.map { "kind:" + $0 })
        t.insert("kind:" + e.category)
        if let v = e.venueKey { t.insert("place:" + v) }
        if let h = e.time { t.insert(h >= "18:00" ? "when:evening" : h >= "12:00" ? "when:afternoon" : "when:morning") }
        if e.free == true { t.insert("free") }
        for w in fold(e.title).split(whereSeparator: { !$0.isLetter }) where w.count > 3 && !dull.contains(String(w)) {
            t.insert("word:" + w)
        }
        return t
    }

    static func fold(_ s: String) -> String {
        s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: .init(identifier: "fr_FR"))
    }

    private static let dull: Set<String> = [
        "avec", "pour", "dans", "chez", "sans", "sous", "leur", "leurs", "nous", "vous", "cette", "entre", "tout", "tous",
        "with", "from", "this", "that", "your", "nice", "cannes", "antibes", "menton", "azur", "cote", "event", "janvier",
        "fevrier", "mars", "avril", "juin", "juillet", "aout", "septembre", "octobre", "novembre", "decembre", "2026", "2027",
    ]
}

/// The weekend, summed up: what the Friday note says and the page it opens.
struct Weekend {
    struct Pick: Identifiable {
        let event: Event
        let day: String
        let time: String?
        let reason: String?
        var id: String { event.id }
    }

    /// Already saved and on this weekend.
    let saved: [Pick]
    let picks: [Pick]
    let total: Int
    /// The first day of it, which the note calls today.
    let opens: String
    let yours: Int
    let knowsYou: Bool
    /// One or two hearts are a hint, not yet a "kind of thing".
    private let sure: Bool
    /// The town it is about; nil for the whole coast.
    let town: String?
    /// The home town had nothing on, so this is the whole coast instead.
    let quietTown: String?

    var place: String { town.map { "in \($0)" } ?? "on the coast" }

    /// Friday to Sunday; what is left of it once the weekend has started.
    static func days(from today: String) -> [String] {
        switch Day.weekday(today) {
        case 1: [today]
        case 7: [today, Day.offset(1, from: today)]
        case let w: (0...2).map { Day.offset(6 - w + $0, from: today) }
        }
    }

    init(events: [Event], saved hearts: [Event], home: String = HomeTown.name, now: Date = Date()) {
        let today = Day.string(now), days = Self.days(from: today)
        let (first, last) = (days.first!, days.last!)
        opens = first
        let clock = Self.clock(now)
        func on(_ e: Event, _ day: String) -> Bool { e.start <= day && e.lastDay >= day && e.next(from: day).day == day }
        /// The first showing still to come this weekend.
        func showing(_ e: Event) -> (day: String, time: String?)? {
            for d in days where on(e, d) {
                let times = (e.showtimes?[d] ?? [e.time].compactMap { $0 }).sorted()
                guard d == today, !times.isEmpty else { return (d, times.first) }
                if let t = times.first(where: { $0 > clock }) { return (d, t) }
            }
            return nil
        }
        func short(_ town: Set<String>) -> [Event] {
            events.filter { e in !e.isLongRun && HomeTown.matches(e, town) && showing(e) != nil }
        }
        var here: Set<String> = home.isEmpty ? [] : [home]
        var list = short(here)
        quietTown = list.isEmpty && !home.isEmpty ? home : nil
        if quietTown != nil { here = []; list = short(here) }
        town = here.first

        let taste = Taste(saved: hearts, listings: events)
        knowsYou = !taste.isEmpty
        sure = hearts.count > 2
        let mine = Set(hearts.map(\.id))
        let liked = Set(list.filter { mine.contains($0.id) || taste.likes($0) }.map(\.id))
        total = list.count
        yours = liked.count

        func pick(_ e: Event, _ why: String?) -> Pick? { showing(e).map { Pick(event: e, day: $0.day, time: $0.time, reason: why) } }

        // Saved events count wherever they are, not only at home. A long run is
        // saved for its last day, so it is only listed when that is now. A play
        // with set dates is saved for the next one, as in the calendar.
        saved = Self.inOrder(hearts.filter { $0.lastDay >= first && $0.start <= last && (!$0.isLongRun || $0.dates != nil || $0.lastDay <= last) }
            .compactMap { pick($0, $0.isLongRun && $0.lastDay <= last ? "Ends \(Day.weekdayDate($0.lastDay))" : nil) })

        // Exhibitions are on every day, so they aren't windows, but someone who
        // saves exhibitions should still hear about one.
        let runs = events.filter { $0.isLongRun && HomeTown.matches($0, here) && taste.likes($0) && $0.start <= last && $0.lastDay >= first }
        var pool = (list + runs).filter { !mine.contains($0.id) }.compactMap { e -> (Pick, Double)? in
            guard let p = pick(e, taste.reason(e)) else { return nil }
            var s = taste.score(e)
            if e.time != nil { s += 0.3 }
            if e.venue != nil { s += 0.2 }
            if e.isApproximate { s -= 0.1 }
            if e.isLongRun { s -= 0.5 }
            return (p, s)
        }
        .sorted { ($0.0.day, $0.0.time ?? "99", $0.0.event.title) < ($1.0.day, $1.0.time ?? "99", $1.0.event.title) }

        // One at a time, each choice making its own kind and day less likely
        // next, so five picks aren't five milongas on Saturday.
        var chosen: [Pick] = []
        while chosen.count < 5, !pool.isEmpty {
            func worth(_ c: (Pick, Double)) -> Double {
                c.1 - chosen.reduce(0) { $0 + ($1.event.category == c.0.event.category ? 0.7 : 0) + ($1.day == c.0.day ? 0.45 : 0) }
            }
            let best = pool.indices.max { worth(pool[$0]) < worth(pool[$1]) || (worth(pool[$0]) == worth(pool[$1]) && $0 > $1) }!
            let p = pool.remove(at: best).0
            chosen.append(p)
            let title = Taste.fold(p.event.title)
            pool.removeAll { Taste.fold($0.0.event.title) == title }
        }
        picks = Self.inOrder(chosen)
    }

    private static func inOrder(_ p: [Pick]) -> [Pick] {
        p.sorted { ($0.day, $0.time ?? "99", $0.event.title) < ($1.day, $1.time ?? "99", $1.event.title) }
    }

    private static func clock(_ d: Date) -> String {
        let c = Day.calendar.dateComponents([.hour, .minute], from: d)
        return String(format: "%02d:%02d", c.hour ?? 0, c.minute ?? 0)
    }

    // MARK: words

    /// "51 things to do in Nice, and 13 look like your kind of thing."
    var summary: String {
        let quiet = quietTown.map { "Quiet in \($0), so here's the whole coast. " } ?? ""
        guard total > 0 else { return "Nothing else is listed this weekend. Have a slow one." }
        let things = quiet + "\(total) thing\(total == 1 ? "" : "s") to do \(place)"
        guard knowsYou else { return things + "." }
        guard sure else { return things + ". Save a few more and this page gets better at knowing you." }
        switch yours {
        case 0: return things + ". None are your usual, so here's something different."
        case 1: return things + ", and one looks like your kind of thing."
        default: return things + ", and \(yours) look like your kind of thing."
        }
    }

    /// The Friday note: what is saved first, then the picks.
    var note: (title: String, body: String)? {
        guard total > 0 || !saved.isEmpty else { return nil }
        let lines = Self.inOrder(Array(saved.prefix(1)) + (picks.filter { $0.reason != nil } + picks.filter { $0.reason == nil }).prefix(saved.isEmpty ? 3 : 2)).map { p -> String in
            let when = p.day == opens ? "Today" : Day.weekdayName(p.day)
            let name = p.event.title.count > 42 ? p.event.title.prefix(40).trimmingCharacters(in: .whitespaces) + "…" : p.event.title
            return "\(when)\(p.time.map { " \($0)" } ?? ""): \(name)"
        }
        let rest = sure && yours > 1 ? "\(total) things on, \(yours) of them your kind." : "\(total) thing\(total == 1 ? "" : "s") on."
        return ("It's Friday. Your weekend \(place)", (lines + [rest]).joined(separator: "\n"))
    }
}
