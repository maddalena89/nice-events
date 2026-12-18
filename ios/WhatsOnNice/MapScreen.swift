import SwiftUI
import MapKit

/// Dots = whatever the list shows (same filters), like the site's map.
/// Faded dots sit on a town centre because the venue couldn't be placed.
struct MapScreen: View {
    @Environment(EventStore.self) private var store
    @State private var position: MapCameraPosition = .region(
        MKCoordinateRegion(center: .init(latitude: 43.7009, longitude: 7.2683),
                           latitudinalMeters: 9000, longitudinalMeters: 9000))
    @State private var selected: String?
    @State private var opened: Event?
    @State private var location = CLLocationManager()

    /// More dots than this and the map turns to porridge (and slows down);
    /// the soonest ones win.
    private let cap = 400

    private var placed: [Event] {
        let list = store.sections.flatMap(\.events) + store.runningNow
        return Array(list.filter(\.hasPlace).prefix(cap))
    }

    var body: some View {
        @Bindable var store = store
        let events = placed
        NavigationStack {
            Map(position: $position, selection: $selected) {
                UserAnnotation()
                ForEach(events) { e in
                    Marker(e.title, systemImage: Category.symbol(for: e.category),
                           coordinate: .init(latitude: e.lat!, longitude: e.lon!))
                        .tint(e.isApproximate ? Theme.muted : Theme.accent)
                        .tag(e.id)
                }
            }
            .mapStyle(.standard(pointsOfInterest: .excludingAll))
            .mapControls {
                MapUserLocationButton()
                MapCompass()
                MapScaleView()
            }
            .safeAreaInset(edge: .top) {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(DateFilter.chips, id: \.self) { chip in
                            let on = store.dateFilter == chip
                            Button(chip.title) { store.dateFilter = chip }
                                .font(Theme.font(14, .bold, relativeTo: .subheadline))
                                .padding(.horizontal, 12)
                                .frame(minHeight: 36)
                                .foregroundStyle(on ? Theme.paper : Theme.ink)
                                .background(on ? Theme.ink : Theme.field)
                                .overlay(Rectangle().stroke(on ? Color.clear : Theme.fieldLine, lineWidth: 1))
                                .accessibilityAddTraits(on ? .isSelected : [])
                        }
                        Text("\(events.count) on the map")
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
                opened = id.flatMap { id in events.first { $0.id == id } }
            }
            .sheet(item: $opened, onDismiss: { selected = nil }) { e in
                NavigationStack { EventDetail(event: e) }
                    .presentationDetents([.medium, .large])
            }
            .onAppear {
                // Only asks once; MapUserLocationButton then works.
                if location.authorizationStatus == .notDetermined { location.requestWhenInUseAuthorization() }
            }
            .toolbar(.hidden, for: .navigationBar)
        }
    }
}
