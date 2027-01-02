import SwiftUI

/// Multi-select towns: top five by event count, then all towns A–Z.
struct TownSheet: View {
    @Environment(EventStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var query = ""

    var body: some View {
        let options = store.townOptions
        let found = TownChooser.matching(query, in: options.top + options.rest)
        NavigationStack {
            List {
                if query.isEmpty {
                    Section("Most events") { ForEach(options.top, id: \.self, content: row) }
                    Section("All towns A–Z") { ForEach(options.rest, id: \.self, content: row) }
                } else if found.isEmpty {
                    Text("No town matches “\(query)”.").foregroundStyle(Theme.muted)
                } else {
                    ForEach(found, id: \.self, content: row)
                }
            }
            .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search towns")
            .autocorrectionDisabled()
            .navigationTitle("Towns")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Just Nice") { store.towns = ["Nice"] }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Done") { dismiss() }.bold()
                }
                ToolbarItem(placement: .bottomBar) {
                    Button(store.towns.isEmpty ? "All towns shown" : "Show all towns") { store.towns = [] }
                        .disabled(store.towns.isEmpty)
                }
            }
        }
        .presentationDetents([.medium, .large])
    }

    private func row(_ town: String) -> some View {
        Button {
            if store.towns.contains(town) { store.towns.remove(town) } else { store.towns.insert(town) }
        } label: {
            HStack {
                Text(town).foregroundStyle(Theme.ink)
                Spacer()
                if store.towns.contains(town) { Image(systemName: "checkmark").foregroundStyle(Theme.accent).bold() }
            }
        }
        .accessibilityAddTraits(store.towns.contains(town) ? .isSelected : [])
    }
}

/// Categories (the site's 12-box grid), Free, and a calendar. Tick as many
/// categories and days as you like.
struct FilterSheet: View {
    @Environment(EventStore.self) private var store
    @Environment(\.dismiss) private var dismiss

    @Environment(\.dynamicTypeSize) private var typeSize
    /// One box a line once the words are too big for two.
    private var columns: [GridItem] {
        Array(repeating: GridItem(.flexible(), spacing: 6), count: typeSize.isAccessibilitySize ? 1 : 2)
    }

    var body: some View {
        @Bindable var store = store
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    Kicker(text: "Category")
                    LazyVGrid(columns: columns, spacing: 6) {
                        box(title: "All the events", symbol: "square.grid.2x2", on: store.categories.isEmpty) { store.categories = [] }
                        ForEach(Category.all, id: \.key) { c in
                            box(title: c.name, symbol: Category.symbol(for: c.key), on: store.categories.contains(c.key)) {
                                if store.categories.remove(c.key) == nil { store.categories.insert(c.key) }
                            }
                        }
                    }

                    Toggle(isOn: $store.freeOnly) {
                        Text("Free events only").font(Theme.font(17, .bold))
                    }
                    .tint(Theme.accent)

                    VStack(alignment: .leading, spacing: 8) {
                        Kicker(text: "From a date")
                        DatePicker("From", selection: fromDay, in: Day.calendar.startOfDay(for: Date())..., displayedComponents: .date)
                            .datePickerStyle(.graphical)
                            .tint(Theme.accent)
                            .environment(\.calendar, Day.calendar)
                            .environment(\.timeZone, Day.zone)
                    }
                }
                .padding(16)
            }
            .background(Theme.paper)
            .navigationTitle("Filters")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Reset") { store.categories = []; store.freeOnly = false; store.dateFilters = [.next30] }
                }
                ToolbarItem(placement: .topBarTrailing) { Button("Show \(store.visibleCount)") { dismiss() }.bold() }
            }
        }
    }

    /// One day on the calendar, and the list starts there: what is on that
    /// day and everything after it. Today is simply "Any date".
    private var fromDay: Binding<Date> {
        Binding {
            store.dateFilters.from.flatMap(Day.date) ?? Day.calendar.startOfDay(for: Date())
        } set: { picked in
            let day = Day.string(picked)
            store.dateFilters = [day <= Day.today ? .any : .from(day)]
        }
    }

    private func box(title: String, symbol: String, on: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: 10) {
                Image(systemName: symbol).font(.title3)
                Text(title).font(Theme.font(15, .bold, relativeTo: .subheadline)).multilineTextAlignment(.leading)
            }
            .frame(maxWidth: .infinity, minHeight: 78, alignment: .topLeading)
            .padding(12)
            .foregroundStyle(on ? Color.white : Theme.ink)
            .background(on ? Theme.accent : Theme.field)
            .overlay(Rectangle().stroke(on ? Color.clear : Theme.fieldLine, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}

