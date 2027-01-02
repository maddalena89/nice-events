import SwiftUI

/// What is running: exhibitions, plays and seasons that are on for days or
/// weeks, and the cinémathèque's week.
///
/// On the list a run shows twice, the day it opens and the day it closes.
/// Everything in between is here, the ones closing soonest first, so "what
/// can I still see" has one place.
struct OngoingScreen: View {
    @Environment(EventStore.self) private var store
    @State private var path: [Event] = []
    @State private var showTowns = false

    var body: some View {
        let groups = store.ongoing
        NavigationStack(path: $path) {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0, pinnedViews: [.sectionHeaders]) {
                    VStack(alignment: .leading, spacing: 10) {
                        Button { showTowns = true } label: {
                            Label(store.townSummary, systemImage: "mappin").lineLimit(1)
                        }
                        .buttonStyle(BoxButtonStyle())
                        Text("On for several days. On the list they show the day they open and the day they close.")
                            .font(Theme.font(13, relativeTo: .footnote))
                            .foregroundStyle(Theme.muted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.horizontal, 16)
                    .padding(.bottom, 8)

                    if groups.isEmpty {
                        EmptyNote(text: store.events.isEmpty
                                  ? "Nothing loaded yet."
                                  : "Nothing is running in these towns right now.",
                                  reset: store.towns.isEmpty ? nil : { store.towns = [] })
                    }
                    ForEach(groups) { group in
                        Section {
                            ForEach(group.events) { e in
                                NavigationLink(value: e) { row(e, in: group) }.buttonStyle(.plain)
                            }
                        } header: {
                            DayHeader(day: "", count: group.events.count, title: group.title)
                        }
                    }
                }
            }
            .background(Theme.paper)
            .navigationTitle("Ongoing")
            .navigationDestination(for: Event.self) { EventPages($0, in: groups.flatMap(\.events)) }
            .sheet(isPresented: $showTowns) { TownSheet() }
        }
        .onChange(of: store.closeSheets) { path = [] }
    }

    /// A run under way is read by when it ends; one still to open, and a
    /// screening, by when it starts.
    @ViewBuilder private func row(_ e: Event, in group: EventStore.RunGroup) -> some View {
        if group.id == "soon" || group.id.hasPrefix("cine|") {
            EventRow(event: e, showDate: true, showVenue: !group.id.hasPrefix("cine|"))
        } else {
            EventRow(event: e, day: Day.today, when: e.lastDay == Day.today ? "Today" : Day.shortDate(e.lastDay))
        }
    }
}
