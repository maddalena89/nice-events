import SwiftUI
import MapKit
import EventKit
import EventKitUI

struct EventDetail: View {
    @Environment(EventStore.self) private var store
    @Environment(\.openURL) private var openURL
    let event: Event
    @State private var addingToCalendar = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                FlowRow(spacing: 10) {
                    // Each category is a way back to the list, filtered to it.
                    ForEach(event.tags, id: \.self) { key in
                        Button { store.showCategory(key) } label: {
                            HStack(spacing: 4) {
                                Kicker(text: Category.name(for: key), color: Theme.accentText)
                                Image(systemName: "chevron.right")
                                    .font(.system(size: 10, weight: .bold))
                                    .foregroundStyle(Theme.accentText)
                            }
                            .frame(minHeight: 44)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("All \(Category.name(for: key)) events")
                    }
                    if event.free == true { Kicker(text: "Free", color: Theme.accentText).frame(minHeight: 44) }
                }

                Text(event.title)
                    .font(.custom("HelveticaNeue-Bold", size: 32, relativeTo: .largeTitle))
                    .tracking(-0.8)
                    .foregroundStyle(Theme.ink)
                    .accessibilityAddTraits(.isHeader)

                VStack(alignment: .leading, spacing: 8) {
                    info("calendar", whenText)
                    if let v = event.venue { info("mappin.and.ellipse", "\(v), \(event.town)") }
                    else { info("mappin.and.ellipse", event.town) }
                    if event.online == true { info("globe", "Online") }
                }

                actions

                if let note = event.note, !note.isEmpty {
                    Text(note)
                        .font(Theme.font(17))
                        .foregroundStyle(Theme.softInk)
                        .fixedSize(horizontal: false, vertical: true)
                }

                if event.hasPlace, let lat = event.lat, let lon = event.lon { miniMap(lat, lon) }

                if let src = event.sourceURL {
                    Button { openURL(src) } label: {
                        HStack {
                            Text("Details & tickets on \(src.host()?.replacingOccurrences(of: "www.", with: "") ?? "the organiser's site")")
                            Spacer()
                            Image(systemName: "arrow.up.right")
                        }
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(BoxButtonStyle(filled: true))
                    Text("Always check with the organiser before you go: times and prices change.")
                        .font(Theme.font(13, relativeTo: .footnote))
                        .foregroundStyle(Theme.muted)
                }
                comingUp
            }
            .padding(16)
        }
        .background(Theme.paper)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                ShareLink(item: event.siteURL, subject: Text(event.title),
                          message: Text("\(event.title) — \(Day.line(for: event)), \(event.town)"))
            }
        }
        .sheet(isPresented: $addingToCalendar) {
            CalendarEditor(event: event).ignoresSafeArea()
        }
    }

    /// The venue is the question a card raises and does not answer: you read
    /// "Théâtre Francis-Gag" and want to know what else is on there. The site
    /// answered it for the same day only, which for most places is nothing.
    @ViewBuilder
    private var comingUp: some View {
        if let more = store.venueIndex.comingUp(after: event) {
            VStack(alignment: .leading, spacing: 0) {
                Kicker(text: "Coming up at \(more.venue.name)", color: Theme.ink)
                    .lineLimit(2)
                    .padding(.bottom, 7)
                    .accessibilityAddTraits(.isHeader)
                Rectangle().fill(Theme.ink).frame(height: 1.5)
                ForEach(more.rows) { other in
                    NavigationLink(value: other) {
                        EventRow(event: other, showDate: true, showVenue: false)
                    }
                    .buttonStyle(.plain)
                }
                // The Palais Nikaïa has sixty-nine of these, so six of them
                // must not look like all of them.
                if more.total > more.rows.count {
                    Button("All \(more.total) at \(more.venue.name)") {
                        store.showVenue(more.venue.id)
                    }
                    .font(Theme.font(13, .bold, relativeTo: .footnote))
                    .foregroundStyle(Theme.accentText)
                    .frame(minHeight: 44)
                    .buttonStyle(.plain)
                }
            }
            .padding(.top, 10)
        }
    }

    private var whenText: String {
        if let dates = event.dates, dates.count > 1, event.lastDay != event.start {
            return dates.map { Day.label($0) }.joined(separator: ", ") + (event.time.map { " · \($0)" } ?? "")
        }
        if event.lastDay != event.start { return Day.line(for: event) + (event.time.map { " · from \($0)" } ?? "") }
        return Day.label(event.start, long: true) + (event.time.map { " · \($0)" } ?? "")
    }

    private func info(_ symbol: String, _ text: String) -> some View {
        Label {
            Text(text).font(Theme.font(17, .medium)).foregroundStyle(Theme.ink)
        } icon: {
            Image(systemName: symbol).foregroundStyle(Theme.muted)
        }
    }

    private var actions: some View {
        let saved = store.isSaved(event)
        return FlowRow(spacing: 8) {
            Button { store.toggleSaved(event) } label: {
                Label(saved ? (store.isInCalendar(event) ? "Saved · in Calendar" : "Saved") : "Save",
                      systemImage: saved ? "heart.fill" : "heart")
            }
            // Saving already puts it in the calendar; this button is only for
            // people who switched that off in More.
            if !CalendarSync.isOn {
                Button { addingToCalendar = true } label: { Label("Calendar", systemImage: "calendar.badge.plus") }
            }
            if event.hasPlace {
                Button(action: directions) { Label("Directions", systemImage: "arrow.triangle.turn.up.right.diamond") }
            }
        }
        .buttonStyle(BoxButtonStyle())
        .labelStyle(.titleAndIcon)
    }

    private func miniMap(_ lat: Double, _ lon: Double) -> some View {
        let here = CLLocationCoordinate2D(latitude: lat, longitude: lon)
        return VStack(alignment: .leading, spacing: 6) {
            Map(initialPosition: .region(MKCoordinateRegion(center: here, latitudinalMeters: 900, longitudinalMeters: 900)),
                interactionModes: []) {
                Marker(event.venue ?? event.town, coordinate: here).tint(event.isApproximate ? .gray : Theme.accent)
            }
            .frame(height: 180)
            .onTapGesture(perform: directions)
            if event.isApproximate {
                Text("Place approximate: the pin is on the town centre.")
                    .font(Theme.font(13, relativeTo: .footnote))
                    .foregroundStyle(Theme.muted)
            }
        }
    }

    private func directions() {
        guard let lat = event.lat, let lon = event.lon else { return }
        let item = MKMapItem(placemark: MKPlacemark(coordinate: .init(latitude: lat, longitude: lon)))
        item.name = event.venue ?? event.title
        item.openInMaps()
    }
}

/// Apple's own "add event" screen. Since iOS 17 it runs outside the app, so it
/// needs no calendar permission at all: the user sees and confirms everything.
struct CalendarEditor: UIViewControllerRepresentable {
    let event: Event
    @Environment(\.dismiss) private var dismiss

    func makeCoordinator() -> Coordinator { Coordinator(dismiss: dismiss) }

    func makeUIViewController(context: Context) -> EKEventEditViewController {
        let ekStore = EKEventStore()
        let ek = CalendarSync.makeEvent(event, in: ekStore)
        let vc = EKEventEditViewController()
        vc.eventStore = ekStore
        vc.event = ek
        vc.editViewDelegate = context.coordinator
        return vc
    }

    func updateUIViewController(_ vc: EKEventEditViewController, context: Context) {}

    final class Coordinator: NSObject, EKEventEditViewDelegate {
        let dismiss: DismissAction
        init(dismiss: DismissAction) { self.dismiss = dismiss }
        func eventEditViewController(_ controller: EKEventEditViewController, didCompleteWith action: EKEventEditViewAction) {
            dismiss()
        }
    }
}
