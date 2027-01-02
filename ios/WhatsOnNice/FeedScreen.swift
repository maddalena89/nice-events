import SwiftUI

struct FeedScreen: View {
    @Environment(EventStore.self) private var store
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var showTowns = false
    @State private var showFilters = false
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
            .navigationDestination(for: Event.self) { EventPages($0, in: store.listed) }
            .toolbar(.hidden, for: .navigationBar)
            .sheet(isPresented: $showTowns) { TownSheet() }
            .sheet(isPresented: $showFilters) { FilterSheet() }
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
        // Already the biggest thing on the page: growing it with the reader's
        // text size only pushed the list off the screen.
        .font(.custom("HelveticaNeue-Bold", fixedSize: size))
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
                TextField("Search events, venues, towns", text: $store.query,
                          prompt: Text("Search events, venues, towns").foregroundStyle(Theme.muted))
                    .font(Theme.font(17))
                    .autocorrectionDisabled()
                    .submitLabel(.search)
                if store.isSearching {
                    Button { store.query = "" } label: {
                        Image(systemName: "xmark.circle.fill").frame(width: 44, height: 44).contentShape(Rectangle())
                    }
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

            let row = typeSize > .xLarge ? AnyLayout(FlowRow(spacing: 8)) : AnyLayout(HStackLayout(spacing: 8))
            row {
                Button { showTowns = true } label: {
                    Label(store.townSummary, systemImage: "mappin").lineLimit(1)
                }
                .disabled(store.isSearching)
                .opacity(store.isSearching ? 0.35 : 1)
                Button { showFilters = true } label: {
                    Text(store.activeFilterCount > 0 ? "Filters · \(store.activeFilterCount)" : "Filters")
                }
                if typeSize <= .xLarge { Spacer(minLength: 0) }
                let running = store.ongoingCount
                if running > 0, !store.isSearching {
                    Button { store.tab = .ongoing } label: { Text("Ongoing \(running)") }
                }
            }
            .buttonStyle(BoxButtonStyle())
        }
        .padding(.horizontal, 16)
        .padding(.top, 18)
        .padding(.bottom, 8)
    }

    /// The five date chips fill the width exactly, so none is cut off
    /// ("Next 30 days" became "30 days" to make room). Several can be on at
    /// once. Days picked in Filters show under them, each removable.
    private var dateChips: some View {
        @Bindable var store = store
        return VStack(alignment: .leading, spacing: 8) {
            // Bigger text wraps onto more lines rather than shrinking to "T…".
            let row = typeSize > .xLarge ? AnyLayout(FlowRow(spacing: 6)) : AnyLayout(ChipRow(spacing: 5))
            row {
                ForEach(DateFilter.chips, id: \.self) { chip in
                    let on = store.dateFilters.contains(chip)
                    Button {
                        withAnimation(.snappy(duration: 0.28)) { store.dateFilters.toggle(chip) }
                    } label: {
                        Text(chip.title)
                            .font(Theme.font(14, .bold, relativeTo: .subheadline))
                            .lineLimit(1)
                            .minimumScaleFactor(0.7)
                            .padding(.horizontal, typeSize > .xLarge ? 12 : 4)
                            .frame(maxWidth: typeSize > .xLarge ? nil : .infinity, minHeight: 44)
                            .foregroundStyle(on ? Theme.paper : Theme.ink)
                            .background(on ? Theme.ink : Color.clear)
                            .overlay(Rectangle().stroke(on ? Color.clear : Theme.fieldLine, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(chip.title)
                    .accessibilityAddTraits(on ? .isSelected : [])
                }
            }
            if let from = store.dateFilters.from {
                Button { withAnimation(.snappy(duration: 0.28)) { store.dateFilters.toggle(.from(from)) } } label: {
                    Label("From \(Day.label(from, long: true))", systemImage: "xmark.circle.fill")
                        .font(Theme.font(14, .bold, relativeTo: .subheadline))
                        .foregroundStyle(Theme.accentText)
                        .frame(minHeight: 44)
                }
                .buttonStyle(.plain)
                .accessibilityHint("Goes back to the next 30 days")
            }
            let days = store.dateFilters.days
            if !days.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 16) {
                        ForEach(days, id: \.self) { d in
                            Button { withAnimation(.snappy(duration: 0.28)) { store.dateFilters.toggle(.day(d)) } } label: {
                                Label(Day.label(d), systemImage: "xmark.circle.fill")
                                    .font(Theme.font(14, .bold, relativeTo: .subheadline))
                                    .foregroundStyle(Theme.accentText)
                                    .frame(minHeight: 44)
                            }
                            .buttonStyle(.plain)
                            .accessibilityHint("Removes this day")
                        }
                    }
                }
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
        } else if sections.isEmpty, !store.runningNow.isEmpty {
            // Nothing on a single day, but exhibitions and other long runs are:
            // show those here instead of an empty page (Menton, mid-November).
            runs(store.runningNow)
        } else if sections.isEmpty {
            EmptyNote(text: store.isSearching
                      ? "Nothing matches “\(store.query)”."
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
            // A search reaches the runs too, wherever they are in their dates.
            if store.isSearching, !store.runningNow.isEmpty { runs(store.runningNow) }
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

/// Left to right, onto a new line when the next one doesn't fit.
struct FlowRow: Layout {
    var spacing: CGFloat = 8

    private func frames(_ width: CGFloat, _ subviews: Subviews) -> (rects: [CGRect], size: CGSize) {
        var rects: [CGRect] = [], x: CGFloat = 0, y: CGFloat = 0, line: CGFloat = 0, widest: CGFloat = 0
        for v in subviews {
            var s = v.sizeThatFits(.unspecified)
            if s.width > width { s = v.sizeThatFits(.init(width: width, height: nil)) }
            if x > 0, x + s.width > width { x = 0; y += line + spacing; line = 0 }
            rects.append(CGRect(origin: .init(x: x, y: y), size: s))
            x += s.width + spacing
            line = max(line, s.height)
            widest = max(widest, x - spacing)
        }
        return (rects, CGSize(width: widest, height: y + line))
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        frames(proposal.width ?? .infinity, subviews).size
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        // A hair of slack: rounding must not push the last one to a new line.
        for (v, r) in zip(subviews, frames(bounds.width + 0.5, subviews).rects) {
            v.place(at: CGPoint(x: bounds.minX + r.minX, y: bounds.minY + r.minY), proposal: .init(r.size))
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
            // The day is what the list is read by, so it is the biggest thing
            // between the title and the events: a heading, not a label.
            Text((title ?? Day.label(day, long: true)).uppercased())
                .font(.custom("HelveticaNeue-Bold", size: 22, relativeTo: .title2))
                .tracking(-0.3)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
            // The day's forecast mark, as on the site (without the year).
            if title == nil, let w = store.weather[day] {
                Image(systemName: Weather.symbol(w))
                    .font(.system(size: 18, weight: .medium))
                    .accessibilityLabel(Weather.label(w))
            }
            if title == nil, day == Day.today || day == Day.offset(1) {
                Text(Day.weekdayDate(day))
                    .font(Theme.font(15, relativeTo: .subheadline))
                    .foregroundStyle(Theme.muted)
                    .lineLimit(1)
            }
            Spacer()
            Text("\(count)").font(Theme.font(15, relativeTo: .subheadline)).foregroundStyle(Theme.muted)
        }
        .foregroundStyle(Theme.ink)
        .padding(.horizontal, 16)
        .padding(.top, 16)
        .padding(.bottom, 8)
        .background(Theme.paper)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ink).frame(height: 2) }
        .accessibilityAddTraits(.isHeader)
    }
}

extension FeedScreen {
    /// Long runs, as one group under the days.
    @ViewBuilder func runs(_ running: [Event]) -> some View {
        Section {
            ForEach(running) { e in
                NavigationLink(value: e) { EventRow(event: e, day: Day.today, when: Day.shortDate(e.lastDay)) }
                    .buttonStyle(.plain)
            }
        } header: {
            DayHeader(day: "", count: running.count, title: "Ongoing")
        }
    }
}

struct EventRow: View {
    @Environment(EventStore.self) private var store
    @Environment(\.openURL) private var openURL
    @Environment(\.dynamicTypeSize) private var typeSize
    /// The time and date columns grow with the text in them.
    @ScaledMetric(relativeTo: .subheadline) private var timeWidth: CGFloat = 48
    @ScaledMetric(relativeTo: .subheadline) private var dateWidth: CGFloat = 78
    let event: Event
    var showDate = false
    /// The day it is listed under, for shows whose time changes by day.
    var day: String? = nil
    /// Replaces the date when the event started long ago ("Running").
    var when: String? = nil
    /// Off on a venue page and under "Coming up at …", where every row is at
    /// the same place and the line would only repeat the heading.
    var showVenue = true

    private var whenText: String? { when ?? (showDate ? Day.labelYear(event.start) : time) }

    /// What VoiceOver reads for the whole row.
    private var spoken: String {
        [event.title, whenText,
         showVenue ? [event.venue, event.town].compactMap { $0 }.joined(separator: ", ") : nil,
         runTag?.text,
         event.tags.map(Category.name(for:)).joined(separator: ", "),
         event.free == true ? "Free" : nil,
         event.lastDay != event.start ? Day.line(for: event) : nil,
         store.isSaved(event) ? "Saved" : nil]
            .compactMap { $0 }.joined(separator: ", ")
    }

    private var time: String? { day.map { store.time(of: event, on: $0) } ?? event.time }

    /// A run on the list says which end of it this is: the day it closes is
    /// the one not to miss, so that one is red.
    private var runTag: (text: String, color: Color)? {
        guard event.isLongRun, let day else { return nil }
        if day == event.lastDay { return ("Last day", Theme.alert) }
        if day == event.start { return ("Opens", Theme.accentText) }
        return nil
    }

    var body: some View {
        // At the accessibility sizes the time sits above the title: beside it,
        // there would be room for two words a line.
        let big = typeSize.isAccessibilitySize
        let columns = big ? AnyLayout(VStackLayout(alignment: .leading, spacing: 4)) : AnyLayout(HStackLayout(alignment: .top, spacing: 12))
        HStack(alignment: .top, spacing: 12) {
        columns {
            // labelYear, not label: a venue's programme runs years out, and
            // "Sat 12 Feb" with no year is a wrong answer on a 2028 date.
            Text(whenText ?? "—")
                .font(Theme.font(15, .bold, relativeTo: .subheadline))
                .monospacedDigit()
                .lineLimit(1)
                .minimumScaleFactor(0.6)
                .foregroundStyle(time == nil && !showDate ? Theme.muted : Theme.ink)
                .frame(width: big ? nil : showDate || when != nil ? dateWidth : timeWidth, alignment: .leading)
            VStack(alignment: .leading, spacing: 4) {
                // No link here: the whole row opens the event page, and the
                // organiser's page is one button further in.
                Text(event.title)
                    .font(Theme.font(17, .bold, relativeTo: .headline))
                    .foregroundStyle(Theme.ink)
                    .multilineTextAlignment(.leading)
                if showVenue {
                    Text(event.placeLine)
                        .font(Theme.font(14, relativeTo: .subheadline))
                        .foregroundStyle(Theme.softInk)
                        .lineLimit(big ? nil : 2)
                }
                FlowRow(spacing: 8) {
                    if let runTag { Kicker(text: runTag.text, color: runTag.color) }
                    // Every category the event is filed under (primary first), so a
                    // dance class listed under Workshops says why it is there.
                    Kicker(text: event.tags.map(Category.name(for:)).joined(separator: " · "))
                    if event.free == true { Kicker(text: "Free", color: Theme.accentText) }
                    if event.lastDay != event.start { Kicker(text: Day.line(for: event)) }
                }
            }
        }
            Spacer(minLength: 0)
            Button { store.toggleSaved(event) } label: {
                Image(systemName: store.isSaved(event) ? "heart.fill" : "heart")
                    .foregroundStyle(store.isSaved(event) ? Theme.accent : Theme.muted)
                    .frame(minWidth: 44, minHeight: 44)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(store.isSaved(event) ? "Remove from saved" : "Save")
        }
        .padding(.leading, 16)
        .padding(.trailing, 4)
        .padding(.vertical, 10)
        .contentShape(Rectangle())
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.rule).frame(height: 1).padding(.leading, 16) }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spoken)
        .accessibilityActions {
            Button(store.isSaved(event) ? "Remove from saved" : "Save") { store.toggleSaved(event) }
            if let src = event.sourceURL { Button("Open the organiser's page") { openURL(src) } }
        }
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
