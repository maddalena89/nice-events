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
    @State private var opened: MapSpot?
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
        let events = (store.sections.flatMap(\.events) + store.runningNow).filter(\.hasPlace)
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
    /// in (about 300 m across), or all one address: show the list instead.
    private func open(_ spot: MapSpot) {
        let perMeter = MKMapPointsPerMeterAtLatitude(spot.coordinate.latitude)
        let across = scale * width
        guard spot.places.count > 1, across > 300 * perMeter else { opened = spot; return }
        let xs = spot.places.map(\.x), ys = spot.places.map(\.y)
        let spread = max(xs.max()! - xs.min()!, ys.max()! - ys.min()!)
        let side = max(min(spread * 1.8, across / 2), 250 * perMeter)
        let mid = MKMapPoint(x: (xs.max()! + xs.min()!) / 2, y: (ys.max()! + ys.min()!) / 2)
        selected = nil
        withAnimation {
            position = .rect(MKMapRect(x: mid.x - side / 2, y: mid.y - side / 2, width: side, height: side))
        }
    }

    /// The time if it's the day you're looking at, otherwise the date.
    private func tag(for e: Event) -> String? {
        // A long run with no known show days: any date here would be a guess.
        if e.showDaysUnknown { return nil }
        let day = store.day(of: e)
        if store.isOneDay || day == Day.today {
            return store.time(of: e, on: day)
        }
        return Day.shortDate(day)
    }

    var body: some View {
        let spots = spots
        let count = spots.reduce(0) { $0 + $1.events.count }
        NavigationStack {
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
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(DateFilter.chips, id: \.self) { chip in
                            let on = store.dateFilters.contains(chip)
                            Button(chip.title) { store.dateFilters.toggle(chip) }
                                .font(Theme.font(14, .bold, relativeTo: .subheadline))
                                .padding(.horizontal, 12)
                                .frame(minHeight: 44)
                                .foregroundStyle(on ? Theme.paper : Theme.ink)
                                .background(on ? Theme.ink : Theme.field)
                                .overlay(Rectangle().stroke(on ? Color.clear : Theme.fieldLine, lineWidth: 1))
                                .accessibilityLabel(chip.spokenTitle)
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
                .background(.thinMaterial)
            }
            .onChange(of: store.closeSheets) { opened = nil }
            .onChange(of: selected) { _, id in
                if let spot = spots.first(where: { $0.id == id }) { open(spot) }
            }
            .overlay(alignment: .bottom) {
                if count == 0, !store.events.isEmpty { emptyNote }
            }
            .sheet(item: $opened, onDismiss: { selected = nil }) { spot in
                NavigationStack {
                    if spot.events.count == 1 {
                        EventDetail(event: spot.first)
                            // Without this the "Coming up at …" rows do nothing
                            // when the card came from a map pin: this stack
                            // declares no destination for Event, while SpotList
                            // below declares its own.
                            .navigationDestination(for: Event.self) { EventDetail(event: $0) }
                    } else { SpotList(spot: spot) }
                }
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
        let listed = store.visibleCount + store.runningNow.count
        return VStack(alignment: .leading, spacing: 10) {
            Text(listed > 0
                 ? "The list has \(listed == 1 ? "1 event" : "\(listed) events"), but no place we can put on the map."
                 : store.isOnlyTonight
                 ? "Nothing listed from 18:00 tonight. Try Today, or more towns."
                 : "Nothing on the map for these filters. Try another day or more towns.")
                .font(Theme.font(16))
                .foregroundStyle(Theme.ink)
            Button("Reset filters") { store.resetFilters() }.buttonStyle(BoxButtonStyle())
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

/// All the events at one pin.
struct SpotList: View {
    @Environment(EventStore.self) private var store
    let spot: MapSpot

    /// One day chosen: the time. Several: the next day it is on.
    private func when(_ e: Event) -> String {
        let day = store.day(of: e)
        if e.showDaysUnknown, e.start < day || e.start <= Day.today { return "Running" }
        if store.isOneDay, let t = store.time(of: e, on: day) { return t }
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
        .navigationDestination(for: Event.self) { EventDetail(event: $0) }
    }
}
