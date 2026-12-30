import WidgetKit
import Foundation

/// What the widgets read: the copy the app left, or the website's own list
/// when that copy is getting old, so they stay right if the app isn't opened.
enum WidgetData {
    private static let url = URL(string: "https://whatsonnice.com/events.json")!

    static var town: String { AppGroup.defaults?.string(forKey: AppGroup.townKey) ?? "Nice" }

    static var saved: [Event] {
        guard let data = AppGroup.defaults?.data(forKey: AppGroup.savedKey) else { return [] }
        return (try? JSONDecoder().decode([Event].self, from: data)) ?? []
    }

    /// nil when there is nothing to show at all: no copy and no connection.
    static func events() async -> [Event]? {
        let file = AppGroup.feedFile
        let written = file.flatMap { try? FileManager.default.attributesOfItem(atPath: $0.path)[.modificationDate] as? Date }
        if let file, let written, written > Date().addingTimeInterval(-6 * 3600), let stored = read(file) { return stored }
        var req = URLRequest(url: url)
        req.timeoutInterval = 15
        if let (data, resp) = try? await URLSession.shared.data(for: req), (resp as? HTTPURLResponse)?.statusCode == 200,
           let feed = try? JSONDecoder().decode(Feed.self, from: data) {
            if let file { try? data.write(to: file, options: .atomic) }
            return feed.events
        }
        return file.flatMap(read)
    }

    private static func read(_ file: URL) -> [Event]? {
        guard let data = try? Data(contentsOf: file) else { return nil }
        return (try? JSONDecoder().decode(Feed.self, from: data))?.events
    }

    /// Tonight changes by the half hour: things start at 20:30 too. Times are a
    /// quarter past and to, just after `Picks.evening` lets a started event go.
    static func halfHours(from now: Date) -> [Date] {
        let hour = Day.calendar.dateInterval(of: .hour, for: now)?.start ?? now
        let marks = (0..<56).map { hour.addingTimeInterval(Double($0) * 1800 + 900) }.filter { $0 > now }
        let midnight = Day.calendar.startOfDay(for: now.addingTimeInterval(86400))
        return ([now, midnight] + marks).sorted()
    }

    /// Now, then every hour on the hour for a day, so finished events leave
    /// and "Today" turns over at midnight even if iOS is slow to ask again.
    static func moments(from now: Date) -> [Date] {
        let hour = Day.calendar.dateInterval(of: .hour, for: now)?.end ?? now.addingTimeInterval(3600)
        return [now] + (0..<24).map { hour.addingTimeInterval(Double($0) * 3600) }
    }
}
