import Foundation

/// The folder and settings the app and its widgets share on the phone.
enum AppGroup {
    static let id = "group.com.whatsonnice.app"
    static let savedKey = "saved.events.v1"
    static let townKey = HomeTown.key

    static var defaults: UserDefaults? { UserDefaults(suiteName: id) }
    static var feedFile: URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: id)?.appendingPathComponent("events.json")
    }
}

/// Where a tap on a widget goes.
enum WidgetLink: Equatable {
    case event(String), category(String), today, tomorrow, weekend, saved, map

    var url: URL {
        var c = URLComponents()
        c.scheme = "whatsonnice"
        switch self {
        case .event(let slug): c.host = "event"; c.queryItems = [.init(name: "id", value: slug)]
        case .category(let key): c.host = "category"; c.queryItems = [.init(name: "id", value: key)]
        case .today: c.host = "today"
        case .tomorrow: c.host = "tomorrow"
        case .weekend: c.host = "weekend"
        case .saved: c.host = "saved"
        case .map: c.host = "map"
        }
        return c.url!
    }

    init?(_ url: URL) {
        guard let c = URLComponents(url: url, resolvingAgainstBaseURL: false), c.scheme == "whatsonnice" else { return nil }
        let id = c.queryItems?.first { $0.name == "id" }?.value
        switch (c.host, id) {
        case ("event", let id?): self = .event(id)
        case ("category", let id?) where Category.all.contains { $0.key == id }: self = .category(id)
        case ("today", _), ("tonight", _): self = .today   // "tonight": widgets drawn by 1.3
        case ("tomorrow", _): self = .tomorrow
        case ("weekend", _): self = .weekend
        case ("saved", _): self = .saved
        case ("map", _): self = .map
        default: return nil
        }
    }
}
