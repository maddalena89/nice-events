import SwiftUI

/// What the Friday note opens: a few things worth going out for, chosen from
/// what has been saved. Drawn like the introduction, in the icon's blue.
struct WeekendScreen: View {
    @Environment(EventStore.self) private var store
    @State private var weekend: Weekend?
    @State private var path: [Event] = []
    /// How far the page is pulled down past its top, and whether by a finger:
    /// a quick scroll back up bounces too, and must not close it.
    @State private var pull: CGFloat = 0
    @GestureState private var touching = false

    var body: some View {
        NavigationStack(path: $path) {
            VStack(spacing: 0) {
                HStack {
                    Color.clear.frame(height: 44).contentShape(Rectangle())
                        .gesture(DragGesture().onEnded { if $0.translation.height > 80 { close() } })
                    Button("Close") { close() }
                        .buttonStyle(.plain)
                        .font(Theme.font(16, .bold))
                        .frame(minWidth: 44, minHeight: 44, alignment: .trailing)
                }
                .padding(.horizontal, 20)
                .padding(.top, 6)
                ScrollView {
                    page
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 20)
                        .padding(.bottom, 20)
                        .background(GeometryReader { g in
                            let y = g.frame(in: .named("page")).minY
                            Color.clear.onChange(of: y) { pull = y }
                        })
                }
                .coordinateSpace(.named("page"))
                .scrollBounceBehavior(.always)
                .simultaneousGesture(DragGesture().updating($touching) { _, on, _ in on = true })
                .onChange(of: touching) { if !touching, pull > 60 { close() } }
                seeAll
            }
            .foregroundStyle(.white)
            .background(Welcome.blue.ignoresSafeArea())
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: Event.self) { EventPages($0, in: (weekend.map { $0.saved + $0.picks.filter { $0.reason != nil } + $0.picks.filter { $0.reason == nil } } ?? []).map(\.event)) }
        }
        // White clock and battery on the blue; an event page keeps its own look.
        .preferredColorScheme(path.isEmpty ? .dark : nil)
        .accessibilityAction(.escape) { close() }
        // Chosen when the page opens, so a heart doesn't reshuffle the rows.
        .onAppear(perform: choose)
        .onChange(of: store.generated, choose)
        // The note tapped again with an event open on top: back to the page.
        .onChange(of: store.closeSheets) { path = [] }
    }

    private func close() { withAnimation(.snappy(duration: 0.35)) { store.showWeekend = false } }

    private func choose() {
        guard !store.events.isEmpty else { return }
        weekend = Weekend(events: store.events, saved: store.saved)
    }

    private var page: some View {
        VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 8) {
                // The no-break space: tight tracking otherwise shaves the last
                // letter. One line each, or the line break swallows it.
                VStack(alignment: .leading, spacing: -8) {
                    Text("WHAT'S\u{00A0}")
                    Text("ON THIS\u{00A0}")
                }
                .font(.custom("HelveticaNeue-Bold", fixedSize: 62))
                .tracking(-2.6)
                .fixedSize()
                DayReel()
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("What's on this weekend")
            .accessibilityAddTraits(.isHeader)

            if let w = weekend {
                text(w.summary)
                if !w.saved.isEmpty { card("You saved", w.saved) }
                let yours = w.picks.filter { $0.reason != nil }, others = w.picks.filter { $0.reason == nil }
                if !yours.isEmpty { card("Picked for you", yours) }
                if !others.isEmpty { card(w.knowsYou ? "Something different" : "A few to start with", others) }
                if !w.knowsYou, !w.picks.isEmpty {
                    text("Tap the heart on anything you like. The more you save, the more this page is about you.")
                }
            } else {
                text(store.loadError ?? "Getting the latest events…")
            }
        }
    }

    private func text(_ s: String) -> some View {
        Text(s).font(Theme.font(17)).lineSpacing(3).fixedSize(horizontal: false, vertical: true)
    }

    private func card(_ name: String, _ picks: [Weekend.Pick]) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(name).font(Theme.font(15, .bold)).accessibilityAddTraits(.isHeader)
            VStack(spacing: 0) {
                ForEach(picks) { p in
                    PickRow(pick: p) { path.append(p.event) }
                        .overlay(alignment: .top) {
                            if p.id != picks.first?.id { Rectangle().fill(Welcome.ink).frame(height: 1.5) }
                        }
                }
            }
            .background(.white)
        }
    }

    @ViewBuilder private var seeAll: some View {
        if let w = weekend {
            Button {
                if w.total > 0 { store.showWholeWeekend(in: w.town) } else { store.resetFilters(); store.tab = .feed }
                close()
            } label: {
                Text(w.total > 0 ? "See all \(w.total)" : "See what's coming up")
                    .font(Theme.font(18, .bold, relativeTo: .headline))
                    .frame(maxWidth: .infinity, minHeight: 54)
                    .foregroundStyle(Welcome.ink)
                    .background(.white)
            }
            .buttonStyle(.plain)
            .padding(.horizontal, 20)
            .padding(.top, 8)
            .padding(.bottom, 10)
        }
    }
}

/// The introduction's white box: here it rolls through the days and stops on
/// the weekend.
private struct DayReel: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private static let words = ["FRIDAY", "SATURDAY", "SUNDAY", "WEEKEND"]
    private static let line: CGFloat = 72
    @State private var at = 0

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Self.words, id: \.self) { w in
                Text(w + "\u{00A0}")
                    .font(.custom("HelveticaNeue-Bold", fixedSize: 62))
                    .tracking(-2.6)
                    .lineLimit(1)
                    .minimumScaleFactor(0.5)
                    .frame(height: Self.line)
            }
        }
        .offset(y: -CGFloat(at) * Self.line)
        .frame(maxWidth: .infinity, maxHeight: Self.line, alignment: .topLeading)
        .frame(height: Self.line)
        .clipped()
        .foregroundStyle(Welcome.blue)
        .padding(.horizontal, 12)
        .padding(.vertical, 4)
        .background(.white)
        .task {
            if reduceMotion { at = Self.words.count - 1; return }
            for i in 1..<Self.words.count {
                try? await Task.sleep(for: .seconds(i == 1 ? 0.5 : 0.45))
                withAnimation(.snappy(duration: 0.4)) { at = i }
            }
        }
    }
}

/// The introduction's practice card, for real.
private struct PickRow: View {
    @Environment(EventStore.self) private var store
    @Environment(\.dynamicTypeSize) private var typeSize
    @ScaledMetric(relativeTo: .subheadline) private var whenWidth: CGFloat = 50
    let pick: Weekend.Pick
    let open: () -> Void

    var body: some View {
        let e = pick.event, saved = store.isSaved(e), big = typeSize.isAccessibilitySize
        let columns = big ? AnyLayout(VStackLayout(alignment: .leading, spacing: 4)) : AnyLayout(HStackLayout(alignment: .top, spacing: 12))
        HStack(alignment: .top, spacing: 8) {
            Button(action: open) {
                columns {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(Day.weekdayName(pick.day))
                        if let t = pick.time { Text(t) }
                    }
                    .font(Theme.font(15, .bold, relativeTo: .subheadline))
                    .monospacedDigit()
                    .lineLimit(1)
                    .frame(width: big ? nil : whenWidth, alignment: .leading)
                    VStack(alignment: .leading, spacing: 4) {
                        Text(e.title).font(Theme.font(17, .bold, relativeTo: .headline)).lineLimit(big ? nil : 3)
                        Text(e.placeLine)
                            .font(Theme.font(14, relativeTo: .subheadline))
                            .foregroundStyle(Welcome.grey)
                            .lineLimit(big ? nil : 2)
                        if let why = pick.reason {
                            Text(why)
                                .font(Theme.font(14, .medium, relativeTo: .subheadline))
                                .foregroundStyle(Welcome.blue)
                                .lineLimit(big ? nil : 2)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .multilineTextAlignment(.leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint("Opens the event")
            Button { store.toggleSaved(e) } label: {
                Image(systemName: saved ? "heart.fill" : "heart")
                    .font(.system(size: 22, weight: .medium))
                    .foregroundStyle(Welcome.blue)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(saved ? "Remove \(e.title) from saved" : "Save \(e.title)")
            .sensoryFeedback(.impact(weight: .medium), trigger: saved)
        }
        .foregroundStyle(Welcome.ink)
        .padding(.leading, 14)
        .padding(.trailing, 4)
        .padding(.vertical, 12)
    }
}
