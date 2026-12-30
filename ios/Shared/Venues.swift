import Foundation

/// A place with a programme.
///
/// Which events belong together is decided by niceevents/venues.py at build
/// time and arrives as `venueKey`. Porting the website's 150 lines of regex to
/// Swift was measured against the real feed first: it would have earned exactly
/// one extra merge out of 428, and that one joins two different rooms of the
/// Archives municipales de Cannes — which the project's own rule says not to
/// do. So the app reads the answer rather than computing a third one.
struct Venue: Identifiable, Hashable {
    let id: String          // "palaisnikaia|Nice", the same string the site uses
    let name: String
    let town: String
    let sortKey: String     // "zonmé", not "la zonmé"
    let search: String      // name + town, folded
    let events: [Event]     // soonest first, a run under way counted as today

    var next: Event? { events.first }

    /// "Nice · Next Sat 9 Jan, One Night of Queen", or "On now, …" for a run
    /// that has already started.
    func line(showTown: Bool) -> String {
        var bits = showTown ? [town] : []
        if let e = next {
            let running = e.start <= Day.today && e.lastDay > Day.today
            let when = Day.labelYear(max(e.start, Day.today))
            bits.append(running ? "On now, \(e.title)"
                        : (when == "Today" || when == "Tomorrow")
                          ? "\(when), \(e.title)" : "Next \(when), \(e.title)")
        }
        return bits.joined(separator: " · ")
    }

    /// Anything that is not a letter files under "#" — "Le 109" sorts to "109".
    var letter: String {
        let c = sortKey.prefix(1).uppercased()
        return ("A"..."Z").contains(c) ? c : "#"
    }
}

enum VenueSort: String, CaseIterable {
    case count, az
    var title: String { self == .az ? "A–Z" : "Most events" }
}

struct LetterGroup: Identifiable { let id: String; var venues: [Venue] }

struct VenueIndex {
    let venues: [Venue]
    private let byKey: [String: Venue]
    private let keyOf: [String: String]      // fingerprint -> venue id

    static let empty = VenueIndex(venues: [], byKey: [:], keyOf: [:])
    private init(venues: [Venue], byKey: [String: Venue], keyOf: [String: String]) {
        self.venues = venues; self.byKey = byKey; self.keyOf = keyOf
    }

    init(_ feed: Feed, today: String = Day.today) {
        let named = Dictionary((feed.venues ?? []).map { ($0.key, $0) },
                               uniquingKeysWith: { a, _ in a })
        var groups: [String: (town: String, spellings: [String: Int], events: [Event])] = [:]
        for e in feed.events where !(e.online ?? false) && e.lastDay >= today {
            guard let k = VenueIndex.place(e) else { continue }
            var g = groups[k] ?? (e.town, [:], [])
            g.spellings[VenueIndex.shown(e), default: 0] += 1
            g.events.append(e)
            groups[k] = g
        }
        let built = groups.map { k, g -> Venue in
            let name = named[k]?.name
                ?? g.spellings.max { ($0.value, -$0.key.count) < ($1.value, -$1.key.count) }?.key
                ?? k
            return Venue(id: k,
                         name: name,
                         town: named[k]?.town ?? g.town,
                         sortKey: named[k]?.sort ?? VenueIndex.filed(name),
                         search: VenueIndex.fold(name + " " + g.town),
                         events: g.events.sorted {
                             (max($0.start, today), $0.time ?? "99", $0.title)
                                 < (max($1.start, today), $1.time ?? "99", $1.title)
                         })
        }.sorted {
            $0.sortKey.compare($1.sortKey, locale: Locale(identifier: "fr_FR")) == .orderedAscending
        }

        var k: [String: String] = [:]
        k.reserveCapacity(feed.events.count)
        for v in built { for e in v.events { k[e.fingerprint] = v.id } }
        self.init(venues: built,
                  byKey: Dictionary(built.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a }),
                  keyOf: k)
    }

    func venue(for e: Event) -> Venue? { keyOf[e.fingerprint].flatMap { byKey[$0] } }
    func venue(id: String) -> Venue? { byKey[id] }

    /// Everything else still to come at the same place, counted from the day
    /// this event is on rather than from today: ordered from today, the four
    /// things the Bibliothèque Louis Nucéra runs on one morning would fall
    /// below six earlier dates elsewhere in its own programme.
    func comingUp(after e: Event, limit: Int = 6) -> (venue: Venue, rows: [Event], total: Int)? {
        guard let v = venue(for: e) else { return nil }
        let day = max(e.start, Day.today)
        let rest = v.events
            .filter { $0.fingerprint != e.fingerprint && $0.lastDay >= day }
            .sorted { ($0.next(from: day).day, $0.time ?? "99", $0.title)
                        < ($1.next(from: day).day, $1.time ?? "99", $1.title) }
        guard !rest.isEmpty else { return nil }
        return (v, Array(rest.prefix(limit)), rest.count)
    }

    static func byLetter(_ list: [Venue]) -> [LetterGroup] {
        var out: [LetterGroup] = []
        for v in list {
            if out.last?.id == v.letter { out[out.count - 1].venues.append(v) }
            else { out.append(LetterGroup(id: v.letter, venues: [v])) }
        }
        return out
    }

    // MARK: - the fallback, for a feed cached before venueKey existed

    /// Everything below here exists only so a phone holding a feed built before
    /// 30 Dec 2026 still shows a Venues list instead of an empty one. Grouping
    /// on the raw name gives 428 venues against the Python's 427; the one extra
    /// is a second "Archives municipales de Cannes" row, which is dull. Delete
    /// this once no feed in the wild predates the change.
    private static func place(_ e: Event) -> String? {
        if let k = e.venueKey { return k }
        guard let raw = e.venue, !raw.isEmpty else { return nil }
        let name = shown(e), f = fold(name)
        guard name.count >= 3, f != fold(e.town), !notAPlace(f) else { return nil }
        return f + "|" + e.town
    }

    private static func shown(_ e: Event) -> String {
        String((e.venue ?? "").split(separator: ",", maxSplits: 1,
                                     omittingEmptySubsequences: false).first ?? "")
            .trimmingCharacters(in: CharacterSet(charactersIn: " ,·-"))
    }

    /// A bare address, a stop on the mobile library's round, a source's banner.
    private static func notAPlace(_ f: String) -> Bool {
        guard let first = f.split(separator: " ").first else { return true }
        if first.first?.isNumber == true { return true }
        if f.hasPrefix("arret") { return true }
        if streetLed.contains(first.trimmingCharacters(in: .punctuationCharacters)) { return true }
        return banners.contains { f.hasPrefix($0) }
    }

    /// "Place", "Quai" and "Jardin" are deliberately absent: Place Masséna and
    /// Jardin Albert 1er are real places that really do host things.
    private static let streetLed: Set<String> =
        ["rue", "avenue", "av", "boulevard", "bd", "bvd", "route", "rte", "chemin", "via", "corso"]
    private static let banners =
        ["agenda tango", "ilovenice", "swingin", "restaurant of the week", "centre-ville", "vieux nice"]

    private static func filed(_ name: String) -> String {
        let f = fold(name)
        for a in ["le ", "la ", "les ", "l' ", "l'"] where f.hasPrefix(a) {
            return String(f.dropFirst(a.count))
        }
        return f
    }

    /// The app's fold plus the apostrophe flattening the site has had all
    /// along: a curly ’ survives `.folding`, so "cote d'azur" typed straight
    /// would miss most of the listings that use one.
    static func fold(_ s: String) -> String {
        s.replacingOccurrences(of: "’", with: "'")
            .replacingOccurrences(of: "‘", with: "'")
            .replacingOccurrences(of: "´", with: "'")
            .folding(options: [.diacriticInsensitive, .caseInsensitive],
                     locale: Locale(identifier: "fr_FR"))
    }
}
