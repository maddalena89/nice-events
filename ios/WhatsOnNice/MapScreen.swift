import SwiftUI
import MapKit

/// Everything under one pin: one address, or several too close together to
/// draw side by side at this zoom.
struct MapSpot: Identifiable {
    let id: String
    let events: [Event]       // soonest first
    let tag: String?          // "19:30" today, "31 Dec" later, nil if unknown
    let places: [MKMapPoint]
    var first: Event { events[0] }
    var coordinate: CLLocationCoordinate2D { .init(latitude: first.lat!, longitude: first.lon!) }

    /// White pin: most events here are only placed by town.
    var isApproximate: Bool { events.filter(\.isApproximate).count * 2 > events.count }

    var title: String {
        if places.count > 1 { return "\(places.count) places close together" }
        if events.count == 1 { return first.title }
        if first.isApproximate { return first.town }
        return first.venue ?? first.town
    }
}

/// Pins = whatever the list shows (same filters), like the site's map.
/// White pins sit on a town centre because the venue couldn't be placed.
struct MapScreen: View {
    @Environment(EventStore.self) private var store
    @State private var position: MapCameraPosition = .region(
        MKCoordinateRegion(center: .init(latitude: 43.7009, longitude: 7.2683),
                           latitudinalMeters: 6000, longitudinalMeters: 6000))
    @State private var selected: String?
    /// All the events at one pin, from the card's "All 12 here".
    @State private var opened: MapSpot?
    /// The event on the small card; nil when there is none.
    @State private var card: String?
    @State private var path: [Event] = []
    @State private var region: MKCoordinateRegion?
    @State private var location = LocationAccess()
    @State private var locationOff = false
    @Environment(\.openURL) private var openURL
    @State private var width: CGFloat = 390
    /// Map points per screen point. Kept to steps, so pins only regroup on a real zoom.
    @State private var scale: Double = 6000 * MKMapPointsPerMeterAtLatitude(43.7) / 390

    /// A pin label is roughly this big on screen.
    private static let pinSize = CGSize(width: 100, height: 36)

    private var spots: [MapSpot] {
        // Dated events first: their time says more than "still running".
        let events = store.mapEvents
        var pins: [(events: [Event], places: [MKMapPoint])] = []
        var pinAt: [String: Int] = [:]
        for e in events {
            let key = "\(e.lat!),\(e.lon!)"
            if let i = pinAt[key] { pins[i].events.append(e); continue }
            let p = MKMapPoint(CLLocationCoordinate2D(latitude: e.lat!, longitude: e.lon!))
            // Join the first pin this one would cover, else start a new one.
            if let i = pins.firstIndex(where: {
                abs($0.places[0].x - p.x) < Self.pinSize.width * scale
                    && abs($0.places[0].y - p.y) < Self.pinSize.height * scale
            }) {
                pins[i].events.append(e); pins[i].places.append(p); pinAt[key] = i
            } else {
                pinAt[key] = pins.count
                pins.append(([e], [p]))
            }
        }
        return pins.map { pin in
            let e = pin.events[0]
            return MapSpot(id: "\(e.lat!),\(e.lon!)", events: pin.events, tag: tag(for: e), places: pin.places)
        }
    }

    /// Rounded up, so labels never touch.
    private static func step(_ scale: Double) -> Double { pow(2, (log2(scale) * 4).rounded(.up) / 4) }

    /// Several places under one pin: zoom until they come apart. Already close
    /// in (about 300 m across), or all one address: show its card.
    private func open(_ spot: MapSpot) {
        let perMeter = MKMapPointsPerMeterAtLatitude(spot.coordinate.latitude)
        let across = scale * width
        withAnimation(.snappy(duration: 0.3)) { card = spot.first.id }
        guard spot.places.count > 1, across > 300 * perMeter else { return }
        let xs = spot.places.map(\.x), ys = spot.places.map(\.y)
        let spread = max(xs.max()! - xs.min()!, ys.max()! - ys.min()!)
        let side = max(min(spread * 1.8, across / 2), 250 * perMeter)
        let mid = MKMapPoint(x: (xs.max()! + xs.min()!) / 2, y: (ys.max()! + ys.min()!) / 2)
        withAnimation {
            position = .rect(MKMapRect(x: mid.x - side / 2, y: mid.y - side / 2, width: side, height: side))
        }
    }

    /// The map opens with a pin already lit, so its small card is there to be
    /// seen and swiped: an unlit map does not say that pins open anything.
    /// The next thing on within view, else the first pin there is.
    private func start() {
        let spots = spots
        guard !spots.isEmpty else { return }
        let now = Day.clock()
        let seen = region ?? MKCoordinateRegion(center: .init(latitude: 43.7009, longitude: 7.2683),
                                                latitudinalMeters: 6000, longitudinalMeters: 6000)
        func inView(_ s: MapSpot) -> Bool {
            abs(s.coordinate.latitude - seen.center.latitude) < seen.span.latitudeDelta * 0.3
                && abs(s.coordinate.longitude - seen.center.longitude) < seen.span.longitudeDelta * 0.4
        }
        func upcoming(_ s: MapSpot) -> Bool {
            store.time(of: s.first, on: store.day(of: s.first, in: store.mapDates)).map { $0 >= now } ?? false
        }
        let spot = spots.first { inView($0) && upcoming($0) } ?? spots.first(where: inView) ?? spots[0]
        // The card first, so lighting the pin is not read as a tap on it
        // (a tap zooms into a pin that holds several places).
        card = spot.first.id
        selected = spot.id
        if !inView(spot) {
            position = .region(MKCoordinateRegion(center: spot.coordinate, span: seen.span))
        }
    }

    /// The time if it's the day you're looking at, otherwise the date.
    private func tag(for e: Event) -> String? {
        // A long run with no known show days: any date here would be a guess.
        if e.showDaysUnknown { return nil }
        let day = store.day(of: e, in: store.mapDates)
        if store.isOneDay(store.mapDates) || day == Day.today {
            return store.time(of: e, on: day)
        }
        return Day.shortDate(day)
    }

    var body: some View {
        let spots = spots
        let count = spots.reduce(0) { $0 + $1.events.count }
        // West to east, so swiping the card walks along the coast and the
        // events at one address stay together.
        let along = spots.sorted { ($0.coordinate.longitude, $0.id) < ($1.coordinate.longitude, $1.id) }
        NavigationStack(path: $path) {
            Map(position: $position, selection: $selected) {
                if location.allowed { UserAnnotation() }
                // Last drawn is on top, so the soonest goes last.
                ForEach(spots.reversed()) { spot in
                    Annotation(spot.title, coordinate: spot.coordinate, anchor: .bottom) {
                        MapPin(spot: spot, on: selected == spot.id)
                    }
                    .annotationTitles(.hidden)
                    .tag(spot.id)
                }
            }
            .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { width = max($0, 1) }
            .onMapCameraChange(frequency: .onEnd) { camera in
                region = camera.region
                let now = Self.step(camera.rect.width / width)
                if now != scale { scale = now }
            }
            .mapStyle(.standard(pointsOfInterest: .excludingAll))
            .mapControls {
                if location.allowed { MapUserLocationButton() }
                MapCompass()
                MapScaleView()
            }
            .overlay(alignment: .topTrailing) { if !location.allowed { locateButton } }
            .onChange(of: location.allowed) { _, ok in
                if ok, location.asked { withAnimation { position = .userLocation(fallback: position) } }
            }
            .alert("Location is off for this app", isPresented: $locationOff) {
                Button("Open Settings") { openURL(URL(string: UIApplication.openSettingsURLString)!) }
                Button("Not now", role: .cancel) {}
            } message: {
                Text("Turn it on in Settings to see what's on near you.")
            }
            .safeAreaInset(edge: .top) {
              VStack(spacing: 0) {
                PlacesHeader().padding(.horizontal, 12).padding(.top, 6)
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(DateFilter.chips, id: \.self) { chip in
                            let on = store.mapDates.contains(chip)
                            Button(chip.title) { store.mapDates.toggle(chip) }
                                .font(Theme.font(14, .bold, relativeTo: .subheadline))
                                .padding(.horizontal, 12)
                                .frame(minHeight: 44)
                                .foregroundStyle(on ? Theme.paper : Theme.ink)
                                .background(on ? Theme.ink : Theme.field)
                                .overlay(Rectangle().stroke(on ? Color.clear : Theme.fieldLine, lineWidth: 1))
                                .accessibilityLabel(chip.title)
                                .accessibilityAddTraits(on ? .isSelected : [])
                        }
                        Text("\(count) on the map")
                            .font(Theme.font(13, relativeTo: .footnote))
                            .foregroundStyle(Theme.muted)
                            .padding(.leading, 6)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                }
              }
              .background(.thinMaterial)
            }
            .onChange(of: store.closeSheets) { opened = nil }
            .onChange(of: selected) { _, id in
                guard let id else {
                    withAnimation(.snappy(duration: 0.25)) { card = nil }
                    return
                }
                // Already showing one of its events: the card moved, not a tap.
                if let spot = spots.first(where: { $0.id == id }), !spot.events.contains(where: { $0.id == card }) { open(spot) }
            }
            // The card was swiped: light its pin, and bring it into view.
            .onChange(of: card) { _, id in
                guard let id, let spot = spots.first(where: { $0.events.contains { $0.id == id } }), spot.id != selected else { return }
                selected = spot.id
                if let span = region?.span {
                    withAnimation { position = .region(MKCoordinateRegion(center: spot.coordinate, span: span)) }
                }
            }
            // Zooming regroups the pins, so the lit one may have a new name.
            .onChange(of: scale) {
                if let card, let spot = self.spots.first(where: { $0.events.contains { $0.id == card } }) { selected = spot.id }
            }
            // Other dates or towns: that event may not be on the map any more.
            // The map is never left without a card: another pin takes over.
            .onChange(of: count) {
                if let card, !self.spots.contains(where: { $0.events.contains { $0.id == card } }) {
                    selected = nil
                    self.card = nil
                }
                if card == nil { start() }
            }
            .onAppear { if card == nil { start() } }
            .onChange(of: store.closeSheets) { selected = nil; path = [] }
            .overlay(alignment: .bottom) {
                if count == 0, !store.events.isEmpty { emptyNote }
                else if card != nil {
                    MapCards(spots: along, shown: $card, all: { opened = $0 }, open: { path.append($0) })
                        .transition(.move(edge: .bottom).combined(with: .opacity))
                }
            }
            .navigationDestination(for: Event.self) { EventPages($0, in: along.flatMap(\.events)) }
            .sheet(item: $opened) { spot in
                NavigationStack { SpotList(spot: spot) }
                    .presentationDetents([.medium, .large])
            }
            .toolbar(.hidden, for: .navigationBar)
        }
    }

    /// Stands in for Apple's button until the location is allowed, so the
    /// question comes when someone wants it and not when the map opens.
    private var locateButton: some View {
        Button { if location.canAsk { location.ask() } else { locationOff = true } } label: {
            Image(systemName: "location")
                .font(.system(size: 18, weight: .medium))
                .foregroundStyle(Theme.accentText)
                .frame(width: 44, height: 44)
                .background(.regularMaterial, in: Circle())
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .padding(8)
        .accessibilityLabel("Show my location")
    }

    /// An empty map should say why.
    private var emptyNote: some View {
        let listed = store.sections(for: store.mapDates).reduce(0) { $0 + $1.events.count }
            + store.running(for: store.mapDates).count
        return VStack(alignment: .leading, spacing: 10) {
            Text(listed > 0
                 ? "The list has \(listed == 1 ? "1 event" : "\(listed) events"), but no place we can put on the map."
                 : "Nothing on the map for these filters. Try another day or more towns.")
                .font(Theme.font(16))
                .foregroundStyle(Theme.ink)
            Button("Reset filters") { store.resetFilters(); store.mapDates = [.next30] }.buttonStyle(BoxButtonStyle())
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .background(Theme.paper)
        .overlay(Rectangle().stroke(Theme.ink, lineWidth: 1.5))
        .padding(12)
        .padding(.bottom, 24)   // clear of Apple's map credits
    }
}

/// Whether the map may show where you are; asks only when told to.
@Observable @MainActor
final class LocationAccess: NSObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private var status: CLAuthorizationStatus = .notDetermined
    /// The question was asked just now, from the button.
    private(set) var asked = false

    var allowed: Bool { status == .authorizedWhenInUse || status == .authorizedAlways }
    var canAsk: Bool { status == .notDetermined }

    override init() {
        super.init()
        status = manager.authorizationStatus
        manager.delegate = self
    }

    func ask() { asked = true; manager.requestWhenInUseAuthorization() }

    nonisolated func locationManagerDidChangeAuthorization(_ m: CLLocationManager) {
        let now = m.authorizationStatus
        Task { @MainActor in self.status = now }
    }
}

/// A square label like the site's buttons: what it is, when, and how many more.
struct MapPin: View {
    let spot: MapSpot
    let on: Bool

    var body: some View {
        let solid = !spot.isApproximate || on
        let more = spot.events.count - 1
        VStack(spacing: 0) {
            HStack(spacing: 4) {
                Image(systemName: Category.symbol(for: spot.first.category)).font(.system(size: 11, weight: .bold))
                if let tag = spot.tag { Text(tag).monospacedDigit() }
                if more > 0 { Text("+\(more)").opacity(0.8) }
            }
            .font(.custom("HelveticaNeue-Bold", fixedSize: 13))
            .padding(.horizontal, 6)
            .frame(minWidth: 26, minHeight: 26)
            .foregroundStyle(solid ? Color.white : Theme.ink)
            .background(on ? Color.black : solid ? Theme.accent : Theme.field)
            .overlay(Rectangle().stroke(solid ? Color.white : Theme.ink, lineWidth: 1))
            Rectangle().fill(solid ? Theme.accent : Theme.ink).frame(width: 2, height: 6)
        }
        .fixedSize()
        .contentShape(Rectangle())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel([spot.first.title, spot.tag, more > 0 ? "and \(more) more here" : nil]
            .compactMap { $0 }.joined(separator: ", "))
        .accessibilityHint(spot.places.count > 1 ? "Zooms in" : "")
        .accessibilityAddTraits(.isButton)
    }
}

/// The small card over the map: one event at a time, swiped left and right.
/// A tap opens the event; the map stays in reach behind it.
struct MapCards: View {
    let spots: [MapSpot]
    @Binding var shown: String?
    let all: (MapSpot) -> Void
    let open: (Event) -> Void

    private struct Item: Identifiable {
        let event: Event, spot: MapSpot, place: Int
        var id: String { event.id }
    }

    var body: some View {
        let items = spots.flatMap { s in s.events.enumerated().map { Item(event: $1, spot: s, place: $0 + 1) } }
        ScrollView(.horizontal, showsIndicators: false) {
            LazyHStack(alignment: .bottom, spacing: 8) {
                ForEach(items) { item in
                    MapCard(event: item.event, spot: item.spot, place: item.place, all: { all(item.spot) }, open: { open(item.event) })
                        .containerRelativeFrame(.horizontal)
                        .accessibilityHidden(item.id != shown)
                }
            }
            .scrollTargetLayout()
        }
        // The card is small; at the largest sizes the event page has the room.
        // Set here, so the card's own height stops growing with its text.
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
        .scrollTargetBehavior(.viewAligned)
        .scrollPosition(id: $shown)
        // The edges of the next and previous cards show that there are some.
        .contentMargins(.horizontal, 24, for: .scrollContent)
        .fixedSize(horizontal: false, vertical: true)
        .padding(.bottom, 32)   // clear of Apple's map credits
        .accessibilityScrollAction { edge in
            guard let i = items.firstIndex(where: { $0.id == shown }) else { return }
            let to = edge == .trailing ? i + 1 : edge == .leading ? i - 1 : i
            if items.indices.contains(to) { shown = items[to].id }
        }
    }
}

private struct MapCard: View {
    @Environment(EventStore.self) private var store
    /// One height for every card, so the row doesn't jump while it is swiped.
    @ScaledMetric(relativeTo: .headline) private var height: CGFloat = 146
    let event: Event
    let spot: MapSpot
    let place: Int
    let all: () -> Void
    let open: () -> Void

    private var when: String {
        let day = store.day(of: event, in: store.mapDates)
        if event.showDaysUnknown, event.start <= Day.today { return Day.line(for: event) }
        return [Day.label(day), store.time(of: event, on: day)].compactMap { $0 }.joined(separator: " · ")
    }

    var body: some View {
        let saved = store.isSaved(event), several = spot.events.count > 1
        HStack(alignment: .top, spacing: 4) {
            VStack(alignment: .leading, spacing: 0) {
                Button(action: open) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(when)
                            .font(Theme.font(14, .bold, relativeTo: .subheadline))
                            .foregroundStyle(Theme.accentText)
                            .lineLimit(1)
                        Text(event.title)
                            .font(Theme.font(17, .bold, relativeTo: .headline))
                            .foregroundStyle(Theme.ink)
                            .lineLimit(2)
                        Text(event.placeLine)
                            .font(Theme.font(14, relativeTo: .subheadline))
                            .foregroundStyle(Theme.softInk)
                            .lineLimit(1)
                    }
                    .multilineTextAlignment(.leading)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    .contentShape(Rectangle())
                }
                .accessibilityHint("Opens the event")
                if several {
                    Button(action: all) {
                        Text("\(place) of \(spot.events.count) here · See all")
                            .font(Theme.font(13, .bold, relativeTo: .footnote))
                            .foregroundStyle(Theme.ink)
                            .lineLimit(1)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                            .contentShape(Rectangle())
                    }
                }
            }
            Button { store.toggleSaved(event) } label: {
                Image(systemName: saved ? "heart.fill" : "heart")
                    .font(.system(size: 20, weight: .medium))
                    .foregroundStyle(saved ? Theme.accentText : Theme.muted)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .padding(.top, -10)
            .accessibilityLabel(saved ? "Remove from saved" : "Save")
        }
        .buttonStyle(.plain)
        .padding(.leading, 14)
        .padding(.top, 12)
        .padding(.bottom, several ? 0 : 12)
        .frame(height: height)
        .background(Theme.paper)
        .overlay(Rectangle().strokeBorder(Theme.ink, lineWidth: 1.5))
    }
}

/// All the events at one pin.
struct SpotList: View {
    @Environment(EventStore.self) private var store
    let spot: MapSpot

    /// One day chosen: the time. Several: the next day it is on.
    private func when(_ e: Event) -> String {
        let day = store.day(of: e, in: store.mapDates)
        if e.showDaysUnknown, e.start < day || e.start <= Day.today { return "Running" }
        if store.isOneDay(store.mapDates), let t = store.time(of: e, on: day) { return t }
        return Day.label(day)
    }

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0) {
                if spot.events.contains(where: \.isApproximate) {
                    Text("For some of these we only know the town, so their pin sits in the centre.")
                        .font(Theme.font(14, relativeTo: .subheadline))
                        .foregroundStyle(Theme.muted)
                        .padding(16)
                }
                ForEach(spot.events) { e in
                    NavigationLink(value: e) { EventRow(event: e, showDate: true, when: when(e)) }.buttonStyle(.plain)
                }
            }
        }
        .background(Theme.paper)
        .navigationTitle(spot.title)
        .navigationBarTitleDisplayMode(.inline)
        .navigationDestination(for: Event.self) { EventPages($0, in: spot.events) }
    }
}
