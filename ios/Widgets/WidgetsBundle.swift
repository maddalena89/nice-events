import WidgetKit
import SwiftUI
import AppIntents

@main
struct WhatsOnWidgets: WidgetBundle {
    var body: some Widget {
        SavedWidget()
        TodayWidget()
        WeekendWidget()
        CategoryWidget()
        MapWidget()
    }
}

// MARK: saved

struct SavedEntry: TimelineEntry { let date: Date; let items: [WidgetItem] }

struct SavedProvider: TimelineProvider {
    func placeholder(in: Context) -> SavedEntry { SavedEntry(date: Date(), items: Sample.items) }
    func getSnapshot(in context: Context, completion: @escaping (SavedEntry) -> Void) {
        let items = Picks.saved(WidgetData.saved, now: Date())
        completion(SavedEntry(date: Date(), items: items.isEmpty && context.isPreview ? Sample.items : items))
    }
    func getTimeline(in: Context, completion: @escaping (Timeline<SavedEntry>) -> Void) {
        let saved = WidgetData.saved
        completion(Timeline(entries: WidgetData.moments(from: Date()).map { SavedEntry(date: $0, items: Picks.saved(saved, now: $0)) }, policy: .atEnd))
    }
}

struct SavedWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "saved", provider: SavedProvider()) { SavedEntryView(entry: $0) }
            .configurationDisplayName("Saved")
            .description("The next thing you saved, and what comes after.")
            .supportedFamilies([.systemSmall, .systemMedium, .systemLarge, .accessoryRectangular, .accessoryInline])
    }
}
private struct SavedEntryView: View {
    @Environment(\.widgetFamily) private var family
    let entry: SavedEntry
    var body: some View {
        SavedView(items: entry.items, family: family)
            .widgetURL(family == .systemSmall || family == .accessoryRectangular || family == .accessoryInline
                       ? entry.items.first?.url ?? WidgetLink.saved.url : WidgetLink.saved.url)
            .containerBackground(Theme.paper, for: .widget)
    }
}

// MARK: today

struct TodayEntry: TimelineEntry { let date: Date; let picks: TodayPicks?; let town: String }

struct TodayProvider: TimelineProvider {
    func placeholder(in: Context) -> TodayEntry { TodayEntry(date: Date(), picks: Sample.today, town: "Nice") }
    func getSnapshot(in context: Context, completion: @escaping (TodayEntry) -> Void) {
        Task {
            let real = await entries([Date()])[0]
            completion(context.isPreview && (real.picks?.day.count ?? 0) == 0 ? placeholder(in: context) : real)
        }
    }
    func getTimeline(in: Context, completion: @escaping (Timeline<TodayEntry>) -> Void) {
        Task {
            let all = await entries(WidgetData.halfHours(from: Date()))
            completion(Timeline(entries: all, policy: .after(Date().addingTimeInterval(all[0].picks == nil ? 1800 : 6 * 3600))))
        }
    }
    private func entries(_ dates: [Date]) async -> [TodayEntry] {
        let events = await WidgetData.events(), town = WidgetData.town
        return dates.map { now in TodayEntry(date: now, picks: events.map { Picks.today($0, town: town, now: now) }, town: town) }
    }
}

struct TodayWidget: Widget {
    var body: some WidgetConfiguration {
        // The name it had in 1.3, so one already on a Home Screen stays.
        StaticConfiguration(kind: "tonight", provider: TodayProvider()) { TodayEntryView(entry: $0) }
            .configurationDisplayName("Today")
            .description("What's still to come today in your town.")
            .supportedFamilies([.systemSmall, .systemMedium, .systemLarge, .accessoryRectangular])
    }
}
private struct TodayEntryView: View {
    @Environment(\.widgetFamily) private var family
    let entry: TodayEntry
    var body: some View {
        let list = entry.picks?.isTomorrow == true ? WidgetLink.tomorrow.url : WidgetLink.today.url
        TodayView(picks: entry.picks, town: entry.town, family: family)
            .widgetURL(family == .systemSmall || family == .accessoryRectangular ? entry.picks?.day.items.first?.url ?? list : list)
            .containerBackground(TodayView.ground, for: .widget)
    }
}

// MARK: weekend

struct WeekendEntry: TimelineEntry { let date: Date; let weekend: Weekend?; let town: String; let weather: [String: String] }

struct WeekendProvider: TimelineProvider {
    func placeholder(in: Context) -> WeekendEntry { WeekendEntry(date: Date(), weekend: Sample.weekend, town: "Nice", weather: [:]) }
    func getSnapshot(in context: Context, completion: @escaping (WeekendEntry) -> Void) {
        Task {
            let real = await entries([Date()])[0]
            completion(context.isPreview && (real.weekend?.count ?? 0) == 0 ? placeholder(in: context) : real)
        }
    }
    func getTimeline(in: Context, completion: @escaping (Timeline<WeekendEntry>) -> Void) {
        Task {
            let all = await entries(WidgetData.moments(from: Date()))
            completion(Timeline(entries: all, policy: .after(Date().addingTimeInterval(all[0].weekend == nil ? 1800 : 6 * 3600))))
        }
    }
    private func entries(_ dates: [Date]) async -> [WeekendEntry] {
        async let forecast = Weather.fetch()
        let events = await WidgetData.events(), town = WidgetData.town
        let weather = await forecast ?? Weather.cached
        return dates.map { now in
            WeekendEntry(date: now, weekend: events.map { Picks.weekend($0, town: town, now: now) }, town: town, weather: weather)
        }
    }
}

struct WeekendWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "weekend", provider: WeekendProvider()) { WeekendEntryView(entry: $0) }
            .configurationDisplayName("This weekend")
            .description("Saturday and Sunday in your town.")
            .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
    }
}
private struct WeekendEntryView: View {
    @Environment(\.widgetFamily) private var family
    let entry: WeekendEntry
    var body: some View {
        WeekendView(weekend: entry.weekend, town: entry.town, weather: entry.weather, family: family)
            .widgetURL(WidgetLink.weekend.url)
            .containerBackground(Theme.paper, for: .widget)
    }
}

// MARK: category

enum CategoryChoice: String, AppEnum {
    case concert, expo, scene, danse, visite, atelier, marche, social, business, sport, autre
    static let typeDisplayRepresentation: TypeDisplayRepresentation = "Category"
    /// Spelled out because Xcode reads these at build time; same names as `Category.all`.
    static let caseDisplayRepresentations: [CategoryChoice: DisplayRepresentation] = [
        .concert: "Concerts", .expo: "Exhibitions", .scene: "Stage & theatre", .danse: "Tango & dance",
        .visite: "Guided visits", .atelier: "Talks & workshops", .marche: "Brocantes & fêtes",
        .social: "Social & expat", .business: "Business, tech & AI", .sport: "Sport", .autre: "Clubs & other",
    ]
}

struct ChooseCategory: WidgetConfigurationIntent {
    static let title: LocalizedStringResource = "Choose a category"
    @Parameter(title: "Category", default: .concert) var category: CategoryChoice
}

struct CategoryEntry: TimelineEntry { let date: Date; let key: String; let town: String; let items: [WidgetItem]? }

struct CategoryProvider: AppIntentTimelineProvider {
    func placeholder(in: Context) -> CategoryEntry { CategoryEntry(date: Date(), key: "concert", town: "Nice", items: Sample.concerts) }
    func snapshot(for c: ChooseCategory, in context: Context) async -> CategoryEntry {
        let real = await entries(c.category.rawValue, [Date()])[0]
        return context.isPreview && real.items?.isEmpty != false ? placeholder(in: context) : real
    }
    func timeline(for c: ChooseCategory, in: Context) async -> Timeline<CategoryEntry> {
        let all = await entries(c.category.rawValue, WidgetData.moments(from: Date()))
        return Timeline(entries: all, policy: .after(Date().addingTimeInterval(all[0].items == nil ? 1800 : 6 * 3600)))
    }
    /// Nothing of that kind in town this month: show the whole coast, and say so.
    private func entries(_ key: String, _ dates: [Date]) async -> [CategoryEntry] {
        let events = await WidgetData.events(), town = WidgetData.town
        return dates.map { now in
            guard let events else { return CategoryEntry(date: now, key: key, town: town, items: nil) }
            let here = Picks.category(key, events, town: town, now: now)
            if !here.isEmpty || town.isEmpty { return CategoryEntry(date: now, key: key, town: town, items: Array(here.prefix(8))) }
            return CategoryEntry(date: now, key: key, town: "", items: Array(Picks.category(key, events, town: "", now: now).prefix(8)))
        }
    }
}

struct CategoryWidget: Widget {
    var body: some WidgetConfiguration {
        AppIntentConfiguration(kind: "category", intent: ChooseCategory.self, provider: CategoryProvider()) { CategoryEntryView(entry: $0) }
            .configurationDisplayName("One category")
            .description("Pick what you care about: concerts, exhibitions, tango…")
            .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
    }
}
private struct CategoryEntryView: View {
    @Environment(\.widgetFamily) private var family
    let entry: CategoryEntry
    var body: some View {
        CategoryView(key: entry.key, town: entry.town, items: entry.items, family: family)
            .widgetURL(family == .systemSmall ? entry.items?.first?.url ?? WidgetLink.category(entry.key).url : WidgetLink.category(entry.key).url)
            .containerBackground(Theme.accent, for: .widget)
    }
}
