import SwiftUI

/// Browse by place — the site's fourth view, as a tab.
///
/// Follows SavedScreen rather than the feed: a plain navigation title and the
/// system search field, so it does not read as a second front page with a
/// second masthead.
struct VenuesScreen: View {
    @Environment(EventStore.self) private var store
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var showTowns = false
    // NavigationPath, not [Venue]: this stack pushes a Venue and then an Event
    // from inside it, and a typed [Venue] path silently refuses the Event —
    // tapping a row on a venue page did nothing at all.
    @State private var path = NavigationPath()

    var body: some View {
        @Bindable var store = store
        NavigationStack(path: $path) {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0, pinnedViews: [.sectionHeaders]) {
                    controls
                    content
                }
            }
            .background(Theme.paper)
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: Venue.self) { VenueDetail(venue: $0) }
            .navigationDestination(for: Event.self) { EventPages($0, in: store.programme(of: $0)) }
            .sheet(isPresented: $showTowns) { TownSheet() }
        }
        .onChange(of: store.openVenue) { _, id in
            guard let id, let v = store.venueIndex.venue(id: id) else { return }
            path = NavigationPath()
            path.append(v)
            store.openVenue = nil
        }
    }

    /// Two controls and no more. The feed's own Towns button, sharing
    /// `store.towns` so someone set to Menton gets Menton here; and the site's
    /// two sorts. The Towns button greys out while searching, because search
    /// deliberately reaches past the chosen towns.
    private var controls: some View {
        @Bindable var store = store
        return VStack(alignment: .leading, spacing: 10) {
            PlacesHeader().padding(.top, 6)
            // The list's own search box, like the front page's: the system one
            // lives in a navigation bar, and this page shares its top with the map.
            HStack {
                Image(systemName: "magnifyingglass").foregroundStyle(Theme.muted)
                TextField("Search venues", text: $store.venueQuery,
                          prompt: Text("Search venues").foregroundStyle(Theme.muted))
                    .font(Theme.font(17))
                    .autocorrectionDisabled()
                    .submitLabel(.search)
                if store.isSearchingVenues {
                    Button { store.venueQuery = "" } label: {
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
            let row = typeSize > .xLarge ? AnyLayout(FlowRow(spacing: 8)) : AnyLayout(HStackLayout(spacing: 8))
            row {
                Button { showTowns = true } label: {
                    Label(store.townSummary, systemImage: "mappin").lineLimit(1)
                }
                .buttonStyle(BoxButtonStyle())
                .disabled(store.isSearchingVenues)
                .opacity(store.isSearchingVenues ? 0.35 : 1)
                if typeSize <= .xLarge { Spacer(minLength: 0) }
                ForEach(VenueSort.allCases, id: \.self) { sort in
                    let on = store.venueSort == sort
                    Button { withAnimation(.snappy(duration: 0.2)) { store.venueSort = sort } } label: {
                        Text(sort.title)
                            .font(Theme.font(14, .bold, relativeTo: .subheadline))
                            .foregroundStyle(on ? Theme.ink : Theme.muted)
                            .overlay(alignment: .bottom) {
                                if on { Rectangle().fill(Theme.ink).frame(height: 2).offset(y: 5) }
                            }
                            .frame(minWidth: 44, minHeight: 44)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(on ? .isSelected : [])
                }
            }
            Text(store.venueNote)
                .font(Theme.font(13, relativeTo: .footnote))
                .foregroundStyle(Theme.muted)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 16)
        .padding(.bottom, 14)
    }

    @ViewBuilder private var content: some View {
        let list = store.venueList
        if list.isEmpty {
            EmptyNote(text: store.isSearchingVenues
                      ? "No venue matches “\(store.venueQuery)”."
                      : "No venue in these towns has anything coming up.",
                      reset: store.isSearchingVenues ? nil : { store.towns = [] })
        } else if store.venueSort == .az {
            ForEach(VenueIndex.byLetter(list)) { group in
                Section {
                    ForEach(group.venues) { row($0) }
                } header: {
                    LetterHeader(letter: group.id, count: group.venues.count)
                }
            }
        } else {
            Rectangle().fill(Theme.ink).frame(height: 1.5)
            ForEach(list) { row($0) }
        }
    }

    private func row(_ v: Venue) -> some View {
        NavigationLink(value: v) {
            VenueRow(venue: v, showTown: store.towns.count != 1 || store.isSearchingVenues)
        }
        .buttonStyle(.plain)
    }
}

/// The A–Z divider, the site's .vn-let: the same shape as DayHeader, pinned, so
/// you always know where you are in a list of four hundred.
struct LetterHeader: View {
    let letter: String
    let count: Int
    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(letter).font(Theme.font(22, .bold, relativeTo: .title2)).tracking(-0.4)
            Spacer()
            Text("\(count)").font(Theme.font(13, relativeTo: .footnote)).foregroundStyle(Theme.muted)
        }
        .foregroundStyle(Theme.ink)
        .padding(.horizontal, 16)
        .padding(.top, 14)
        .padding(.bottom, 6)
        .background(Theme.paper)
        .overlay(alignment: .bottom) { Rectangle().fill(Theme.ink).frame(height: 1.5) }
        // One element, not two: without .ignore both the letter and the count
        // carry the whole label, so VoiceOver reads the divider twice.
        .accessibilityElement(children: .ignore)
        .accessibilityAddTraits(.isHeader)
        .accessibilityLabel("\(letter), \(count) venue\(count == 1 ? "" : "s")")
    }
}

/// One venue: the name, how many listings, and what is next. Names run long —
/// "Théâtre National de Nice - Les Franciscains" — so the name wraps and only
/// the line underneath is cut.
struct VenueRow: View {
    let venue: Venue
    var showTown = true
    @Environment(\.dynamicTypeSize) private var typeSize
    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            VStack(alignment: .leading, spacing: 3) {
                Text(venue.name)
                    .font(Theme.font(17, .bold, relativeTo: .headline))
                    .foregroundStyle(Theme.ink)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Text(venue.line(showTown: showTown))
                    .font(Theme.font(13, relativeTo: .footnote))
                    .foregroundStyle(Theme.muted)
                    .multilineTextAlignment(.leading)
                    .lineLimit(typeSize.isAccessibilitySize ? 3 : 1)
            }
            Spacer(minLength: 4)
            Text("\(venue.events.count)")
                .font(Theme.font(13, .bold, relativeTo: .footnote))
                .monospacedDigit()
                .foregroundStyle(Theme.accentText)
            Image(systemName: "chevron.right")
                .font(.system(size: 11, weight: .bold))
                .foregroundStyle(Theme.rule)
                .padding(.top, 2)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 13)
        .contentShape(Rectangle())
        .overlay(alignment: .bottom) {
            Rectangle().fill(Theme.rule).frame(height: 1).padding(.leading, 16)
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(venue.name), \(venue.town), \(venue.events.count) coming up")
    }
}

/// One venue's programme: a flat dated list, not day headings. Across the 427
/// venues there is roughly one listing per distinct day, so day headings would
/// mean one heading per row.
struct VenueDetail: View {
    let venue: Venue

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0) {
                header
                Rectangle().fill(Theme.ink).frame(height: 1.5)
                ForEach(venue.events) { e in
                    NavigationLink(value: e) {
                        // showVenue: false — the venue is the page's own title,
                        // and repeating it on all seventy rows is the kind of
                        // repetition that makes a screen look padded.
                        EventRow(event: e, showDate: true,
                                 when: running(e) ? "On now" : nil, showVenue: false)
                    }
                    .buttonStyle(.plain)
                }
                Text("Listings come from the same nightly gather as the rest of the app. Check with the venue before you go.")
                    .font(Theme.font(12, relativeTo: .caption))
                    .foregroundStyle(Theme.muted)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 28)
            }
        }
        .background(Theme.paper)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                // The same key the website files this place under, so the link
                // opens that venue's programme rather than the front page.
                ShareLink(item: venue.shareURL,
                          subject: Text(venue.name),
                          message: Text("What's on at \(venue.name), \(venue.town)"))
            }
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(venue.name)
                .font(Theme.font(26, .bold, relativeTo: .title))
                .tracking(-0.5)
                .foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text("\(venue.town) · \(venue.events.count) coming up")
                .font(Theme.font(14, relativeTo: .subheadline))
                .foregroundStyle(Theme.muted)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 16)
        .padding(.top, 4)
        .padding(.bottom, 14)
    }

    private func running(_ e: Event) -> Bool {
        e.start <= Day.today && e.lastDay > Day.today
    }
}

extension Venue {
    /// Where this place lives on the website. The key is the same string on
    /// both sides because venues.py ships it, so the link lands on the venue.
    var shareURL: URL {
        let q = id.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
        return URL(string: "https://whatsonnice.com/?venue=\(q)") ?? URL(string: "https://whatsonnice.com")!
    }
}
