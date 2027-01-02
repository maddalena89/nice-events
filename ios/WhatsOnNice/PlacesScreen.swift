import SwiftUI

/// Where things are: the map and the list of venues, as one tab.
///
/// They were two tabs asking the same question two ways. Both stay loaded, so
/// the map keeps where you left it and a venue opened from an event page has
/// its list ready underneath.
struct PlacesScreen: View {
    @Environment(EventStore.self) private var store

    var body: some View {
        let map = store.placesMode == .map
        ZStack {
            MapScreen()
                .opacity(map ? 1 : 0)
                .allowsHitTesting(map)
                .accessibilityHidden(!map)
            VenuesScreen()
                .opacity(map ? 0 : 1)
                .allowsHitTesting(!map)
                .accessibilityHidden(map)
        }
    }
}

/// "Places" and the Map | List switch, the top of both halves.
struct PlacesHeader: View {
    @Environment(EventStore.self) private var store

    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            Text("Places")
                .font(Theme.font(28, .bold, relativeTo: .title))
                .tracking(-0.5)
                .foregroundStyle(Theme.ink)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: 0)
            HStack(spacing: 0) {
                half("Map", .map)
                half("List", .list)
            }
        }
    }

    private func half(_ title: String, _ mode: EventStore.PlacesMode) -> some View {
        let on = store.placesMode == mode
        return Button { store.placesMode = mode } label: {
            Text(title)
                .font(Theme.font(15, .bold, relativeTo: .subheadline))
                .foregroundStyle(on ? Color.white : Theme.ink)
                .frame(minWidth: 84, minHeight: 44)
                .background(on ? Theme.accent : Theme.field)
                .overlay(Rectangle().stroke(on ? Color.clear : Theme.fieldLine, lineWidth: 1))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}
