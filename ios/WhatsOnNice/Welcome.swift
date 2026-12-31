import SwiftUI

/// The first time the app opens: pick a town on the slot machine (with what's
/// on there, live), try the heart, choose the Friday note. Each screen does
/// something; none only explains. Can be replayed from More.
enum Welcome {
    static let seenKey = "welcome.seen"
    /// Fixed colours: this is the app icon's blue in light and dark alike.
    static let blue = Color(UIColor(hex: 0x1F3BFF))
    static let ink = Color(UIColor(hex: 0x0E0E0E))
    static let grey = Color(UIColor(hex: 0x5F5B53))
}

struct WelcomeScreen: View {
    @Environment(EventStore.self) private var store
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let done: () -> Void

    @State var page = 0
    @State private var upcoming: [Event] = []
    @State private var count = 0
    @State private var tried = false
    @State private var asking = false
    @State private var boxWidth: CGFloat = 340

    private var town: String? { store.towns.count == 1 ? store.towns.first : nil }

    var body: some View {
        VStack(spacing: 0) {
            topBar
            ScrollView {
                Group {
                    switch page {
                    case 0: townPage
                    case 1: savePage
                    default: fridayPage
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 20)
                .padding(.top, 20)
                .padding(.bottom, 20)
                .id(page)
                .transition(reduceMotion ? .opacity
                            : .asymmetric(insertion: .move(edge: .trailing).combined(with: .opacity), removal: .opacity))
            }
            .scrollBounceBehavior(.basedOnSize)
            buttons
        }
        .foregroundStyle(.white)
        .background(Welcome.blue.ignoresSafeArea())
        .preferredColorScheme(.dark)      // white clock and battery on the blue
        .onAppear {
            // The reel can only show its own towns.
            if !TownReel.shows(store) { store.towns = ["Nice"] }
            reload()
        }
        .onChange(of: store.towns) { reload() }
        .onChange(of: store.events.count) { reload() }
    }

    private func reload() {
        upcoming = store.upcoming(in: town)
        count = upcoming.count + store.longRuns(in: town).count
    }

    private func go(_ p: Int) { withAnimation(.snappy(duration: 0.35)) { page = p } }

    // MARK: frame

    private var topBar: some View {
        HStack(spacing: 6) {
            if page > 0 {
                Button { go(page - 1) } label: {
                    Image(systemName: "chevron.left").font(.system(size: 17, weight: .bold)).frame(width: 44, height: 44, alignment: .leading).contentShape(Rectangle())
                }
                .accessibilityLabel("Back")
            }
            ForEach(0..<3, id: \.self) { i in
                Rectangle().fill(.white.opacity(i <= page ? 1 : 0.35)).frame(width: 28, height: 4)
            }
            Spacer()
            Button("Skip") { store.useHomeTown(); done() }
                .font(Theme.font(16, .bold))
                .frame(minWidth: 44, minHeight: 44, alignment: .trailing)
        }
        .buttonStyle(.plain)
        .padding(.horizontal, 20)
        .padding(.top, 6)
    }

    @ViewBuilder
    private var buttons: some View {
        VStack(spacing: 4) {
            switch page {
            case 0:
                primary("Start with \(town ?? "Nice")") { store.setHome(town ?? "Nice"); go(1) }
                secondary("Or the whole coast") { store.setHome(nil); go(1) }
            case 1:
                primary("Next") { go(2) }
            default:
                primary("Yes, every Friday") { wantFriday() }.disabled(asking)
                secondary("No thanks") {
                    UserDefaults.standard.set(false, forKey: Notifications.weekendKey)
                    Task { await Notifications.planWeekend(from: store.events) }   // clears one already planned
                    done()
                }
            }
        }
        .padding(.horizontal, 20)
        .padding(.top, 8)
        .padding(.bottom, 10)
    }

    private func primary(_ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(Theme.font(18, .bold, relativeTo: .headline))
                .frame(maxWidth: .infinity, minHeight: 54)
                .foregroundStyle(Welcome.ink)
                .background(.white)
        }
        .buttonStyle(.plain)
    }

    private func secondary(_ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).font(Theme.font(16, .bold)).frame(maxWidth: .infinity, minHeight: 44).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func title(_ s: String) -> some View {
        Text(s)
            .font(.custom("HelveticaNeue-Bold", size: 42, relativeTo: .largeTitle))
            .tracking(-1.4)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
    }

    private func note(_ s: String) -> some View {
        Text(s).font(Theme.font(17)).lineSpacing(3).fixedSize(horizontal: false, vertical: true)
    }

    // MARK: 1 — your town

    private var townPage: some View {
        VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 8) {
                Text("WHAT'S\u{00A0}\nON IN\u{00A0}")
                    .font(.custom("HelveticaNeue-Bold", fixedSize: 62))
                    .tracking(-2.6)
                    .lineSpacing(-8)
                    .accessibilityAddTraits(.isHeader)
                HStack(spacing: 0) {
                    TownReel(fontSize: 62, tracking: -2.6, room: max(80, boxWidth - 64),
                             color: Welcome.blue, fill: max(80, boxWidth - 64), attract: true)
                    Image(systemName: "chevron.up.chevron.down")
                        .font(.system(size: 20, weight: .bold))
                        .foregroundStyle(Welcome.blue)
                        .frame(width: 40)
                        .accessibilityHidden(true)
                }
                .padding(.leading, 12)
                .padding(.trailing, 12)
                .padding(.vertical, 4)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(.white)
                .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { boxWidth = $0 }
            }
            note("Pick your town: drag its name, or tap it to spin.")
            preview
        }
    }

    @ViewBuilder
    private var preview: some View {
        if store.events.isEmpty {
            HStack(spacing: 10) {
                if store.loadError == nil { ProgressView().tint(.white) }
                Text(store.loadError == nil ? "Getting the latest events…" : "You're offline. Pick a town, and the events will load later.")
                    .font(Theme.font(15))
            }
        } else {
            VStack(alignment: .leading, spacing: 0) {
                Text("\(count) \(count == 1 ? "thing" : "things") on in the next 30 days")
                    .font(Theme.font(15, .bold))
                    .contentTransition(.numericText())
                    .padding(.bottom, 8)
                ForEach(upcoming.prefix(3)) { e in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(e.title).font(Theme.font(16, .bold)).lineLimit(1)
                        Text([Day.label(e.start), e.time, e.venue].compactMap { $0 }.joined(separator: " · "))
                            .font(Theme.font(14)).lineLimit(1)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.vertical, 8)
                    .overlay(alignment: .top) { Rectangle().fill(.white.opacity(0.45)).frame(height: 1) }
                    .accessibilityElement(children: .combine)
                }
            }
        }
    }

    // MARK: 2 — the heart

    private var sample: (title: String, day: String, time: String, place: String) {
        if let e = upcoming.first(where: { $0.time != nil && $0.title.count < 40 }) {
            return (e.title, Day.weekdayDate(e.start), e.time!, e.venue ?? e.town)
        }
        return ("Jazz in the old town", Day.weekdayDate(Day.weekend.lowerBound), "20:30", "Nice")
    }

    private var savePage: some View {
        let s = sample
        return VStack(alignment: .leading, spacing: 18) {
            title("One tap, and it's in your calendar.")
            note("Try it: tap the heart. This one is only practice.")

            VStack(spacing: 0) {
                HStack(alignment: .top, spacing: 12) {
                    Text(s.time).font(Theme.font(15, .bold)).lineLimit(1).minimumScaleFactor(0.6).frame(width: 48, alignment: .leading)
                    VStack(alignment: .leading, spacing: 4) {
                        Text(s.title).font(Theme.font(17, .bold))
                        Text(s.place).font(Theme.font(14)).foregroundStyle(Welcome.grey)
                    }
                    Spacer(minLength: 0)
                    Button {
                        withAnimation(.snappy(duration: 0.35)) { tried.toggle() }
                    } label: {
                        Image(systemName: tried ? "heart.fill" : "heart")
                            .font(.system(size: 22, weight: .medium))
                            .foregroundStyle(Welcome.blue)
                            .frame(width: 44, height: 44)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(tried ? "Remove from saved" : "Save")
                    .sensoryFeedback(.impact(weight: .medium), trigger: tried)
                }
                .padding(.leading, 14).padding(.trailing, 4).padding(.vertical, 12)

                if tried {
                    HStack(spacing: 12) {
                        Image(systemName: "calendar.badge.checkmark").font(.system(size: 22))
                            .foregroundStyle(Welcome.blue).frame(width: 48, alignment: .leading)
                        VStack(alignment: .leading, spacing: 2) {
                            Text("In your calendar").font(Theme.font(15, .bold))
                            Text("\(s.day), \(s.time) · alert 2 hours before")
                                .font(Theme.font(14)).foregroundStyle(Welcome.grey)
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(14)
                    .overlay(alignment: .top) { Rectangle().fill(Welcome.ink).frame(height: 1.5) }
                    .transition(.opacity)
                    .accessibilityElement(children: .combine)
                }
            }
            .foregroundStyle(Welcome.ink)
            .background(.white)

            VStack(alignment: .leading, spacing: 14) {
                tip("arrow.up.right", "Tap a title for tickets and the organiser's page.")
                tip("hand.tap", "Tap anywhere else on an event for the map and directions.")
            }
            .padding(.top, 4)
            Text("The first time you save an event, your iPhone asks if the app can use your calendar.")
                .font(Theme.font(14)).fixedSize(horizontal: false, vertical: true)
        }
    }

    private func tip(_ symbol: String, _ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Image(systemName: symbol).font(.system(size: 17, weight: .bold)).frame(width: 26).accessibilityHidden(true)
            note(text)
        }
    }

    // MARK: 3 — Friday

    private var fridayPage: some View {
        let picks = Notifications.weekendPicks(from: store.events, days: Day.weekend)
        return VStack(alignment: .leading, spacing: 18) {
            title("Your weekend, every Friday at 10.")
            note("One short note a week, made on your phone. This is what it would say now:")
            HStack(alignment: .top, spacing: 12) {
                Text("N")
                    .font(.custom("HelveticaNeue-Bold", size: 20))
                    .foregroundStyle(.white)
                    .frame(width: 38, height: 38)
                    .background(Welcome.blue, in: RoundedRectangle(cornerRadius: 9))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 3) {
                    Text(Notifications.weekendTitle).font(Theme.font(16, .bold))
                    Text(picks.isEmpty ? "The best of Saturday and Sunday near you." : Notifications.digestBody(picks))
                        .font(Theme.font(15)).lineLimit(5)
                }
                Spacer(minLength: 0)
            }
            .foregroundStyle(Welcome.ink)
            .padding(14)
            .background(.white, in: RoundedRectangle(cornerRadius: 20))
            .accessibilityElement(children: .combine)
            note("You can change this, and your town, in More.")
        }
    }

    private func wantFriday() {
        asking = true
        Task {
            // Only switched on if the iPhone said yes, so More never shows a
            // note that can't arrive.
            let ok = await Notifications.requestPermission()
            UserDefaults.standard.set(ok, forKey: Notifications.weekendKey)
            if ok { await Notifications.planWeekend(from: store.events) }
            asking = false
            done()
        }
    }
}
