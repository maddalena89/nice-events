import SwiftUI

struct FeedScreen: View {
    @Environment(EventStore.self) private var store
    @State private var showTowns = false
    @State private var showFilters = false
    @State private var showRunning = false
    @Namespace private var chipGlide
    @State private var mastWidth: CGFloat = 370

    var body: some View {
        @Bindable var store = store
        NavigationStack(path: $store.feedPath) {
            ScrollViewReader { reader in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 0, pinnedViews: [.sectionHeaders]) {
                        masthead.id("top")
                        controls
                        content
                    }
                }
                // Sent here from an event's category: close whatever is open
                // and show the top, where "Filters · 1" says what happened.
                .onChange(of: store.closeSheets) {
                    showTowns = false
                    showFilters = false
                    showRunning = false
                    reader.scrollTo("top", anchor: .top)
                }
            }
            .background(Theme.paper)
            // A solid strip behind the clock and battery: without it the list
            // scrolls up under them, blurred, and the sticky day heading sits
            // half-hidden behind the status bar.
            .safeAreaInset(edge: .top, spacing: 0) {
                Color.clear.frame(height: 0).background(Theme.paper)
            }
            .refreshable { await store.refresh() }
            .navigationDestination(for: Event.self) { EventDetail(event: $0) }
            .toolbar(.hidden, for: .navigationBar)
            .sheet(isPresented: $showTowns) { TownSheet() }
            .sheet(isPresented: $showFilters) { FilterSheet() }
            .sheet(isPresented: $showRunning) { RunningNowSheet() }
        }
    }

    // MARK: masthead — the site's big "What's on in Nice"

    private var masthead: some View {
        let size: CGFloat = 58, tracking: CGFloat = -2.4
        let onIn = ("ON IN " as NSString).size(withAttributes: [.font: UIFont(name: "HelveticaNeue-Bold", size: size)!]).width
            + tracking * 6
        return VStack(alignment: .leading, spacing: -6) {
            // The no-break space: tight tracking otherwise shaves the last letter.
            Text("WHAT'S\u{00A0}")
            HStack(alignment: .bottom, spacing: 0) {
                Text("ON IN ")
                if TownReel.shows(store) {
                    // Drag or tap the town: a slot machine that switches the list.
                    TownReel(fontSize: size, tracking: tracking, room: max(80, mastWidth - onIn - 2))
                } else {
                    Text(store.towns.count == 1 ? store.towns.first!.uppercased() + "\u{00A0}" : "THE 06\u{00A0}")
                        .foregroundStyle(Theme.accent)
                        .lineLimit(1)
                        .minimumScaleFactor(0.4)
                }
            }
        }
        .font(.custom("HelveticaNeue-Bold", size: size))
        .tracking(tracking)
        .foregroundStyle(Theme.ink)
        .frame(maxWidth: .infinity, alignment: .leading)
        .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { mastWidth = $0 }
        .padding(.horizontal, 16)
        .padding(.top, 12)
        .accessibilityAddTraits(.isHeader)
    }

    // MARK: search, date chips, town / filters / running now

    private var controls: some View {
        @Bindable var store = store
        return VStack(alignment: .leading, spacing: 12) {
            HStack {
                Image(systemName: "magnifyingglass").foregroundStyle(Theme.muted)
                TextField("Search events, venues, towns", text: $store.query)
                    .font(Theme.font(17))
                    .autocorrectionDisabled()
                    .submitLabel(.search)
                if store.isSearching {
                    Button { store.query = "" } label: { Image(systemName: "xmark.circle.fill") }
                        .foregroundStyle(Theme.muted)
                        .accessibilityLabel("Clear search")
                }
            }
            .padding(.horizontal, 12)
            .frame(minHeight: 48)
            .background(Theme.field)
            .overlay(Rectangle().stroke(Theme.fieldLine, lineWidth: 1))

            dateChips
                .opacity(store.isSearching ? 0.35 : 1)
                .disabled(store.isSearching)

            HStack(spacing: 8) {
                Button { showTowns = true } label: {
                    Label(store.townSummary, systemImage: "mappin").lineLimit(1)
                }
                .disabled(store.isSearching)
                .opacity(store.isSearching ? 0.35 : 1)
                Button { showFilters = true } label: {
                    Text(store.activeFilterCount > 0 ? "Filters · \(store.activeFilterCount)" : "Filters")
                }
                Spacer(minLength: 0)
                let running = store.runningNow.count
                if running > 0 {
                    Button { showRunning = true } label: { Text("Running now \(running)") }
                }
                // Adding an event was reachable from exactly one place in the
                // whole app: a row under the More tab. It is the one thing here
                // that nobody else offers, so it belongs on the screen people
                // actually open. Carries the current town and day with it.
                Button { store.openAdd(town: store.soleTown, day: store.soleDay) } label: {
                    Image(systemName: "plus").font(Theme.font(17, .bold))
                }
                .buttonStyle(BoxButtonStyle(filled: true))
                .accessibilityLabel("Add an event")
            }
            .buttonStyle(BoxButtonStyle())
        }
        .padding(.horizontal, 16)
        .padding(.top, 18)
        .padding(.bottom, 8)
    }

    /// The six date chips fill the width exactly, so none is cut off
    /// ("Next 30 days" became "30 days" to make room). A day picked in
    /// Filters shows as a removable line under them.
    private var dateChips: some View {
        @Bindable var store = store
        return VStack(alignment: .leading, spacing: 8) {
            ChipRow(spacing: 5) {
                ForEach(DateFilter.chips, id: \.self) { chip in
                    let on = store.dateFilter == chip
                    Button {
                        withAnimation(.snappy(duration: 0.28)) { store.dateFilter = chip }
                    } label: {
                        Text(chip.title)
                            .font(Theme.font(14, .bold, relativeTo: .subheadline))
                            .lineLimit(1)
                            .minimumScaleFactor(0.7)
                            .padding(.horizontal, 4)
                            .frame(maxWidth: .infinity, minHeight: 40)
                            .foregroundStyle(on ? Theme.paper : Theme.ink)
                            .background {
                                // The black highlight glides between chips — the one
                                // piece of motion kept from the site.
                                if on { Rectangle().fill(Theme.ink).matchedGeometryEffect(id: "chip", in: chipGlide) }
                            }
                            .overlay(Rectangle().stroke(on ? Color.clear : Theme.fieldLine, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(chip.spokenTitle)
                    .accessibilityAddTraits(on ? .isSelected : [])
                }
            }
            if case .day(let d) = store.dateFilter {
                Button { withAnimation { store.dateFilter = .next30 } } label: {
                    Label("Only \(Day.label(d, long: true))", systemImage: "xmark.circle.fill")
                        .font(Theme.font(14, .bold, relativeTo: .subheadline))
                        .foregroundStyle(Theme.accentText)
                }
                .buttonStyle(.plain)
                .accessibilityHint("Shows the next 30 days again")
            }
        }
    }

    // MARK: the list

    @ViewBuilder
    private var content: some View {
        let sections = store.sections
        if store.events.isEmpty {
            VStack(spacing: 12) {
                if let err = store.loadError {
                    Text(err).foregroundStyle(Theme.muted).multilineTextAlignment(.center)
                    Button("Try again") { Task { await store.refresh() } }.buttonStyle(BoxButtonStyle(filled: true))
                } else {
                    ProgressView()
                }
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 60)
        } else if sections.isEmpty, !store.isSearching, !store.runningNow.isEmpty {
            // Nothing on a single day, but exhibitions and other long runs are:
            // show those here instead of an empty page (Menton, mid-November).
            let running = store.runningNow
            DayHeader(day: "", count: running.count, title: "Running now")
            ForEach(running) { e in
                NavigationLink(value: e) { EventRow(event: e) }.buttonStyle(.plain)
            }
        } else if sections.isEmpty {
            EmptyNote(text: store.isSearching
                      ? "Nothing matches “\(store.query)”."
                      : store.dateFilter == .tonight
                      ? "Nothing listed from 18:00 tonight. Try Today, or more towns."
                      : "Nothing listed for these filters. Try another day or more towns.",
                      reset: { store.resetFilters() },
                      // Carry the view into the form: the town and the day she
                      // was looking at are the two fields she would type first.
                      addEvent: { store.openAdd(town: store.soleTown, day: store.soleDay) })
        } else {
            ForEach(sections) { section in
                Section {
                    ForEach(section.events) { e in
                        NavigationLink(value: e) { EventRow(event: e, day: section.day) }
                            .buttonStyle(.plain)
                    }
                } header: {
                    DayHeader(day: section.day, count: section.events.count)
                }
            }
            Text("Updated \(store.generated.map { $0.formatted(.relative(presentation: .named)) } ?? "recently") · whatsonnice.com")
                .font(Theme.font(12, relativeTo: .caption))
                .foregroundStyle(Theme.muted)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 28)
        }
    }
}

/// One row, full width, each button as wide as its word needs. Equal widths
/// squeezed "Tomorrow" while "Any" had room to spare.
struct ChipRow: Layout {
    var spacing: CGFloat = 5

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let sizes = subviews.map { $0.sizeThatFits(.unspecified) }
        let natural = sizes.reduce(0) { $0 + $1.width } + spacing * CGFloat(max(0, subviews.count - 1))
        return CGSize(width: proposal.replacingUnspecifiedDimensions(by: .init(width: natural, height: 0)).width,
                      height: sizes.map(\.height).max() ?? 0)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let widths = subviews.map { $0.sizeThatFits(.unspecified).width }
        let room = bounds.width - spacing * CGFloat(max(0, subviews.count - 1))
        let natural = widths.reduce(0, +)
        guard natural > 0, room > 0 else { return }
        // Spare room is shared equally; if there's too little, all shrink alike.
        let extra = max(0, room - natural) / CGFloat(subviews.count)
        let scale = min(1, room / natural)
        var x = bounds.minX
        for (view, w) in zip(subviews, widths) {
            let width = w * scale + extra
            view.place(at: CGPoint(x: x, y: bounds.minY), proposal: .init(width: width, height: bounds.height))
            x += width + spacing
        }
    }
}

struct DayHeader: View {
    @Environment(EventStore.self) private var store
    let day: String
    let count: Int
    var title: String? = nil
    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text((title ?? Day.label(day, long: true)).uppercased())
                .font(Theme.font(13, .bold, relativeTo: .footnote))
                .tracking(0.6)
            // The day's forecast mark, as on the site (without the year).
            if title == nil, let w = store.weather[day] {
                Image(systemName: Weather.symbol(w))
                    .font(.system(size: 14, weight: .medium))
                    .accessibilityLabel(Weather.label(w))
            }
            if title == nil, day == Day.today || day == Day.offset(1) {
                Text(Day.weekdayDate(day))
                    .font(Theme.font(13, relativeTo: .footnote))
                    .foregroundStyle(Theme.muted)
            }
            Spacer()
            Text("\(count)").font(Theme.font(13, relativeTo: .footnote)).foregroundStyle(Theme.muted)
        }
        .foregroundStyle(Theme.ink)
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .background(Theme.paper)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ink).frame(height: 1.5) }
        .accessibilityAddTraits(.isHeader)
    }
}

struct EventRow: View {
    @Environment(EventStore.self) private var store
    @Environment(\.openURL) private var openURL
    let event: Event
    var showDate = false
    /// The day it is listed under, for shows whose time changes by day.
    var day: String? = nil
    /// Replaces the date when the event started long ago ("Running").
    var when: String? = nil

    private var time: String? { day.map { store.time(of: event, on: $0) } ?? event.time }

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Text(when ?? (showDate ? Day.label(event.start) : (time ?? "—")))
                .font(Theme.font(15, .bold, relativeTo: .subheadline))
                .monospacedDigit()
                .lineLimit(1)
                .minimumScaleFactor(0.6)
                .foregroundStyle(time == nil && !showDate ? Theme.muted : Theme.ink)
                .frame(width: showDate ? 78 : 48, alignment: .leading)
            VStack(alignment: .leading, spacing: 4) {
                // Same split as the site: the title goes to the organiser's
                // page, the rest of the card opens the event page.
                if let src = event.sourceURL {
                    Button { openURL(src) } label: {
                        (Text(event.title) + Text("\u{00A0}\(Image(systemName: "arrow.up.right"))").font(Theme.font(12, .bold)).foregroundStyle(Theme.muted))
                            .font(Theme.font(17, .bold, relativeTo: .headline))
                            .foregroundStyle(Theme.ink)
                            .multilineTextAlignment(.leading)
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint("Opens the organiser's page")
                } else {
                    Text(event.title)
                        .font(Theme.font(17, .bold, relativeTo: .headline))
                        .foregroundStyle(Theme.ink)
                        .multilineTextAlignment(.leading)
                }
                Text([event.venue, event.town].compactMap { $0 }.joined(separator: " · "))
                    .font(Theme.font(14, relativeTo: .subheadline))
                    .foregroundStyle(Theme.softInk)
                    .lineLimit(2)
                HStack(spacing: 8) {
                    // Every category the event is filed under (primary first), so a
                    // dance class listed under Workshops says why it is there.
                    Kicker(text: event.tags.map(Category.name(for:)).joined(separator: " · "))
                    if event.free == true { Kicker(text: "Free", color: Theme.accentText) }
                    if event.lastDay != event.start { Kicker(text: Day.line(for: event)) }
                }
            }
            Spacer(minLength: 0)
            Button { store.toggleSaved(event) } label: {
                Image(systemName: store.isSaved(event) ? "heart.fill" : "heart")
                    .foregroundStyle(store.isSaved(event) ? Theme.accent : Theme.muted)
                    .frame(width: 44, height: 44)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(store.isSaved(event) ? "Remove from saved" : "Save")
        }
        .padding(.leading, 16)
        .padding(.trailing, 4)
        .padding(.vertical, 10)
        .contentShape(Rectangle())
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.rule).frame(height: 1).padding(.leading, 16) }
    }
}

struct EmptyNote: View {
    let text: String
    var reset: (() -> Void)?
    /// The other thing a person can do with an empty evening: put something in
    /// it. An empty feed used to offer only "Reset filters" — go and look at
    /// something else — when the person standing in a quiet village with a gig
    /// to announce is exactly who this site is for.
    var addEvent: (() -> Void)?
    var body: some View {
        VStack(spacing: 14) {
            Text(text).font(Theme.font(16)).foregroundStyle(Theme.muted).multilineTextAlignment(.center)
            if addEvent != nil {
                Text("Know something that is on? Add it — free, no account.")
                    .font(Theme.font(14)).foregroundStyle(Theme.muted)
                    .multilineTextAlignment(.center)
            }
            if let addEvent { Button("Add an event", action: addEvent).buttonStyle(BoxButtonStyle()) }
            if let reset { Button("Reset filters", action: reset).buttonStyle(BoxButtonStyle()) }
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 32)
        .padding(.vertical, 60)
    }
}
