import WidgetKit
import SwiftUI
import MapKit

/// Today on a map: where things are still to come in your town, and the next
/// one of them in words.
///
/// A widget cannot hold a live map, so the provider takes a picture of one
/// (MKMapSnapshotter) and draws the pins on it. Only places we really know go
/// on: an event pinned to the middle of its town says nothing on a map.

struct MapPlace: Equatable {
    let lat: Double, lon: Double
    let count: Int
}

struct MapEntry: TimelineEntry {
    let date: Date
    let town: String
    /// "Today" or "Tomorrow"; nil when nothing could be loaded.
    let day: String?
    let next: WidgetItem?
    let places: Int
    let events: Int
    let image: UIImage?
}

enum MapPicture {
    /// What is still to come on `day`, with a real place, soonest first.
    static func events(_ all: [Event], town: String, day: String, now: Date) -> [(event: Event, time: String?)] {
        let today = Day.string(now), clock = Day.clock(now)
        let towns: Set<String> = town.isEmpty ? [] : [town]
        var out: [(Event, String?)] = []
        for e in all where e.hasPlace && !e.isApproximate && e.start <= day && e.lastDay >= day
            && HomeTown.matches(e, towns) && !e.showDaysUnknown && e.next(from: day).day == day {
            let times = e.times(on: day)
            let time = day == today ? times.first { $0 >= clock } : times.first
            if day == today, time == nil, !times.isEmpty { continue }     // already started
            out.append((e, time))
        }
        return out.sorted { ($0.1 ?? "99", $0.0.title) < ($1.1 ?? "99", $1.0.title) }
    }

    /// One pin per address, the soonest event's first.
    static func places(_ events: [(event: Event, time: String?)]) -> [MapPlace] {
        var order: [String] = [], at: [String: MapPlace] = [:]
        for (e, _) in events {
            let key = "\(e.lat!),\(e.lon!)"
            if let p = at[key] { at[key] = MapPlace(lat: p.lat, lon: p.lon, count: p.count + 1) }
            else { order.append(key); at[key] = MapPlace(lat: e.lat!, lon: e.lon!, count: 1) }
        }
        return order.compactMap { at[$0] }
    }

    /// The stretch of map that holds the pins, without letting one far-off
    /// village shrink the town to a dot: pins more than 6 km from the middle
    /// one are left outside the picture.
    static func region(_ places: [MapPlace], shape: CGSize) -> MKCoordinateRegion {
        let lats = places.map(\.lat).sorted(), lons = places.map(\.lon).sorted()
        let mid = CLLocation(latitude: lats[lats.count / 2], longitude: lons[lons.count / 2])
        let near = places.filter { CLLocation(latitude: $0.lat, longitude: $0.lon).distance(from: mid) < 6000 }
        let a = near.map(\.lat), o = near.map(\.lon)
        let centre = CLLocationCoordinate2D(latitude: (a.min()! + a.max()!) / 2, longitude: (o.min()! + o.max()!) / 2)
        let north = (a.max()! - a.min()!) * 111_000, east = (o.max()! - o.min()!) * 80_000
        // Room around the pins, and never closer than a few streets.
        let tall = max(north * 1.5, 1400), wide = max(east * 1.5, 1400)
        let ratio = max(shape.width, 1) / max(shape.height, 1)
        return MKCoordinateRegion(center: centre, latitudinalMeters: max(tall, wide / ratio),
                                  longitudinalMeters: max(wide, tall * ratio))
    }

    static func take(_ places: [MapPlace], size: CGSize) async -> UIImage? {
        guard !places.isEmpty, size.width > 10, size.height > 10 else { return nil }
        let options = MKMapSnapshotter.Options()
        options.region = region(places, shape: size)
        options.size = size
        options.traitCollection = UITraitCollection(userInterfaceStyle: .light)
        let look = MKStandardMapConfiguration(emphasisStyle: .muted)
        look.pointOfInterestFilter = .excludingAll
        options.preferredConfiguration = look
        guard let shot = try? await MKMapSnapshotter(options: options).start() else { return nil }
        let blue = UIColor(hex: 0x1F3BFF), ink = UIColor(hex: 0x0E0E0E)
        return UIGraphicsImageRenderer(size: size).image { _ in
            shot.image.draw(at: .zero)
            // The soonest is drawn last, on top, bigger and black.
            for (i, p) in places.enumerated().reversed() {
                let c = shot.point(for: CLLocationCoordinate2D(latitude: p.lat, longitude: p.lon))
                let side: CGFloat = i == 0 ? 18 : 12
                let box = CGRect(x: c.x - side / 2, y: c.y - side / 2, width: side, height: side)
                guard CGRect(origin: .zero, size: size).intersects(box) else { continue }
                UIColor.white.setFill(); UIRectFill(box.insetBy(dx: -1.5, dy: -1.5))
                (i == 0 ? ink : blue).setFill(); UIRectFill(box)
            }
        }
    }
}

struct MapProvider: TimelineProvider {
    func placeholder(in: Context) -> MapEntry {
        MapEntry(date: Date(), town: "Nice", day: "Today", next: Sample.items.first, places: 9, events: 14, image: nil)
    }

    func getSnapshot(in context: Context, completion: @escaping (MapEntry) -> Void) {
        Task { completion(await entry(size: context.displaySize)) }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<MapEntry>) -> Void) {
        Task {
            let e = await entry(size: context.displaySize)
            // One picture an hour: things start, and drop off the map. Sooner
            // when there was nothing to draw, which is usually no connection.
            completion(Timeline(entries: [e], policy: .after(Date().addingTimeInterval(e.image == nil ? 900 : 3600))))
        }
    }

    private func entry(size: CGSize) async -> MapEntry {
        let now = Date(), town = WidgetData.town
        guard let all = await WidgetData.events() else {
            return MapEntry(date: now, town: town, day: nil, next: nil, places: 0, events: 0, image: nil)
        }
        let today = Day.string(now)
        var day = today, name = "Today"
        var list = MapPicture.events(all, town: town, day: day, now: now)
        if list.isEmpty {
            day = Day.offset(1, from: today); name = "Tomorrow"
            list = MapPicture.events(all, town: town, day: day, now: now)
        }
        let places = MapPicture.places(list)
        let next = list.first.map { e, time in
            WidgetItem(id: e.id, slug: e.slug, title: e.title, day: day, time: time,
                       place: e.venue ?? e.town, until: false, today: today)
        }
        return MapEntry(date: now, town: town, day: name, next: next, places: places.count, events: list.count,
                        image: await MapPicture.take(places, size: size))
    }
}

struct MapWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "map", provider: MapProvider()) { MapEntryView(entry: $0) }
            .configurationDisplayName("Map")
            .description("Where things are on today in your town.")
            .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
            .contentMarginsDisabled()
    }
}

private struct MapEntryView: View {
    @Environment(\.widgetFamily) private var family
    @Environment(\.widgetRenderingMode) private var mode
    let entry: MapEntry

    private let paper = Color(UIColor(hex: 0xF4F2ED)), ink = Color(UIColor(hex: 0x0E0E0E))
    private let soft = Color(UIColor(hex: 0x4A463F)), blue = Color(UIColor(hex: 0x1F3BFF))

    var body: some View {
        content
            .widgetURL(WidgetLink.map.url)
            .containerBackground(for: .widget) {
                if let image = entry.image, mode == .fullColor {
                    Image(uiImage: image).resizable().scaledToFill()
                } else {
                    paper
                }
            }
    }

    @ViewBuilder private var content: some View {
        let small = family == .systemSmall
        if let day = entry.day, let next = entry.next {
            VStack(alignment: .leading, spacing: 0) {
                Text("\(day) · \(entry.places) \(entry.places == 1 ? "place" : "places")".uppercased())
                    .font(Theme.font(11, .bold)).tracking(0.6).foregroundStyle(ink)
                    .padding(.horizontal, 7).padding(.vertical, 4)
                    .background(paper)
                    .lineLimit(1).minimumScaleFactor(0.7)
                Spacer(minLength: 6)
                // The small card the app's map has, for the soonest one.
                VStack(alignment: .leading, spacing: 2) {
                    if let time = next.time {
                        Text(time).font(Theme.font(small ? 12 : 13, .bold)).foregroundStyle(blue).widgetAccentable()
                    }
                    Text(next.title).font(Theme.font(small ? 13 : 15, .bold)).foregroundStyle(ink)
                        .lineLimit(2).minimumScaleFactor(0.85)
                    if !small {
                        Text(next.place).font(Theme.font(12)).foregroundStyle(soft).lineLimit(1)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 10).padding(.vertical, 8)
                .background(paper)
                .overlay(Rectangle().stroke(ink, lineWidth: 1.5))
            }
            .padding(small ? 10 : 12)
            .accessibilityElement(children: .combine)
        } else {
            VStack(alignment: .leading, spacing: 4) {
                Text(entry.day == nil ? "Couldn't load events" : "Quiet on the map")
                    .font(Theme.font(15, .bold)).foregroundStyle(ink)
                Text(entry.day == nil ? "It tries again by itself." : "Nothing with a known place today or tomorrow.")
                    .font(Theme.font(12)).foregroundStyle(soft)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
            .padding(14)
        }
    }
}
