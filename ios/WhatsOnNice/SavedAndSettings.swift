import SwiftUI
import UserNotifications

struct SavedScreen: View {
    @Environment(EventStore.self) private var store
    @AppStorage(HomeTown.key) private var home = "Nice"
    @State private var picks: [Event] = []

    var body: some View {
        let items = store.upcomingSaved
        // Keep offering a few until there is a small list, so the first heart
        // doesn't make the other ideas vanish.
        let ideas = items.count < 3 ? Array(picks.filter { !store.isSaved($0) }.prefix(4)) : []
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    if items.isEmpty { SaveInvite(ideas: !ideas.isEmpty) }
                    LazyVStack(spacing: 0) {
                        ForEach(items) { row($0) }
                    }
                    if !ideas.isEmpty {
                        Kicker(text: items.isEmpty ? "A few to start with" : "You might also like", color: Theme.ink)
                            .accessibilityAddTraits(.isHeader)
                            .padding(.horizontal, 16)
                            .padding(.top, items.isEmpty ? 0 : 32)
                            .padding(.bottom, 8)
                        Rectangle().fill(Theme.ink).frame(height: 1)
                        ForEach(ideas) { row($0) }
                    }
                    if items.count < 3 {
                        Button("See everything on") { store.tab = .feed }
                            .buttonStyle(BoxButtonStyle(filled: items.isEmpty && ideas.isEmpty))
                            .padding(16)
                    }
                }
                .animation(.default, value: items.map(\.id))
            }
            .background(Theme.paper)
            .navigationTitle("Saved")
            .navigationBarTitleDisplayMode(items.isEmpty ? .inline : .large)
            .navigationDestination(for: Event.self) { EventPages($0, in: items, or: ideas) }
            .onAppear(perform: pick)
            .onChange(of: store.events.count, pick)
            .onChange(of: home, pick)
        }
    }

    private func row(_ e: Event) -> some View {
        NavigationLink(value: e) { EventRow(event: e, showDate: true) }.buttonStyle(.plain)
    }

    /// One a day in your town from tomorrow, each a different kind. Chosen when
    /// the screen opens, so the rows don't reshuffle while you tap.
    private func pick() {
        func choose(_ town: String?) -> [Event] {
            var kinds = Set<String>(), days = Set<String>()
            return store.upcoming(in: town).filter {
                guard $0.start > Day.today, $0.time != nil, $0.online != true, !store.isSaved($0),
                      !kinds.contains($0.category), !days.contains($0.start) else { return false }
                kinds.insert($0.category); days.insert($0.start)
                return true
            }
        }
        let here = choose(home.isEmpty ? nil : home)
        picks = Array((here.isEmpty ? choose(nil) : here).prefix(7))
    }
}

/// Nothing saved yet: say what saving does, in the site's big type.
private struct SaveInvite: View {
    @AppStorage(CalendarSync.key) private var calendarSync = true
    @AppStorage(Notifications.remindersKey) private var reminders = true
    let ideas: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: -10) {
                Text("SAVE")
                Text("THE ") + Text("DATE").foregroundStyle(Theme.accent)
            }
            .font(.custom("HelveticaNeue-Bold", size: 60, relativeTo: .largeTitle))
            .tracking(-2.5)
            .lineLimit(1)
            .minimumScaleFactor(0.5)
            .foregroundStyle(Theme.ink)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Save the date")
            .accessibilityAddTraits(.isHeader)

            (Text("Tap the ") + Text(Image(systemName: "heart.fill")).foregroundStyle(Theme.accent)
                + Text(" on anything you like the look of. \(whatHappens)"))
                .font(Theme.font(17))
                .foregroundStyle(Theme.softInk)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 16)
        .padding(.top, 20)
        .padding(.bottom, ideas ? 32 : 8)
    }

    /// Only promises what the settings in More really do.
    private var whatHappens: String {
        if calendarSync { return "It's kept here and goes in your calendar, so you can stop remembering it." }
        if reminders { return "It's kept here, and you get a reminder before it starts." }
        return "It's kept here until it's over."
    }
}

struct SettingsScreen: View {
    @Environment(EventStore.self) private var store
    @AppStorage(Notifications.remindersKey) private var reminders = true
    @AppStorage(Notifications.weekendKey) private var weekend = false
    @AppStorage(CalendarSync.key) private var calendarSync = true
    @AppStorage(HomeTown.key) private var home = "Nice"
    @State private var status: UNAuthorizationStatus = .notDetermined
    @Environment(\.openURL) private var openURL
    @Environment(\.scenePhase) private var phase
    /// Opens the store of whichever country the reader is in.
    private static let storeURL = URL(string: "https://apps.apple.com/app/id6849239699")!
    private static let icon = UIImage(named: "AppIcon60x60").map(Image.init(uiImage:)) ?? Image(systemName: "calendar")

    var body: some View {
        NavigationStack {
            Form {
                // The one way to add an event in the app, so it leads the page
                // as a full blue card rather than hiding as a row.
                Section {
                    Button { store.showAdd = true } label: {
                        HStack(spacing: 14) {
                            Image(systemName: "plus")
                                .font(.system(size: 22, weight: .bold))
                                .frame(width: 44, height: 44)
                                .overlay(Rectangle().stroke(.white, lineWidth: 1.5))
                            VStack(alignment: .leading, spacing: 3) {
                                Text("Add an event")
                                    .font(.custom("HelveticaNeue-Bold", size: 22, relativeTo: .title3))
                                Text("Know something that isn't listed? Send it in; it goes live once it's reviewed.")
                                    .font(Theme.font(14, relativeTo: .subheadline))
                                    .opacity(0.85)
                                    .multilineTextAlignment(.leading)
                            }
                            Spacer(minLength: 0)
                            Image(systemName: "chevron.right").font(.system(size: 14, weight: .bold))
                        }
                        .foregroundStyle(.white)
                        .padding(.vertical, 14)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .listRowBackground(Theme.accent)
                }

                Section {
                    Picker("My town", selection: $home) {
                        Text("The whole coast").tag("")
                        let t = store.townOptions
                        ForEach(t.top.contains(home) || t.rest.contains(home) || home.isEmpty ? t.top : [home] + t.top, id: \.self) { Text($0).tag($0) }
                        ForEach(t.rest, id: \.self) { Text($0).tag($0) }
                    }
                    .pickerStyle(.navigationLink)
                } footer: {
                    Text("The list opens here, and the Friday note is about this town.")
                }

                Section {
                    Toggle("Saving adds to my Calendar", isOn: $calendarSync)
                } footer: {
                    Text("One tap on the heart puts the event in your calendar with an alert 2 hours before. For an exhibition, it adds the last day. Unsave it and it comes out again.")
                }

                Section {
                    Toggle("Remind me before saved events", isOn: $reminders)
                    Toggle("This weekend, every Friday", isOn: $weekend)
                    Button("See this weekend's page") { store.openWeekend(sliding: true) }
                    if status == .denied {
                        Button("Turn on in Settings") {
                            openURL(URL(string: UIApplication.openNotificationSettingsURLString)!)
                        }
                    }
                } header: {
                    Text("Notifications")
                } footer: {
                    Text(status == .denied
                         ? "Notifications are off for this app in the iPhone's Settings."
                         : calendarSync
                            ? "Your calendar already alerts you for saved events; this reminder is only used when an event couldn't go into the calendar. The Friday note picks a few things for the weekend, based on what you save. That's worked out on your phone and stays there."
                            : "Reminders come 2 hours before (or at 9:00 on the day for all-day events). The Friday note picks a few things for the weekend, based on what you save. That's worked out on your phone and stays there.")
                }

                Section("What's on in Nice") {
                    Button("Show the introduction again") { store.showWelcome = true }
                    Link("Open whatsonnice.com", destination: URL(string: "https://whatsonnice.com")!)
                    Link("Privacy", destination: URL(string: "https://whatsonnice.com/privacy.html")!)
                }

                Section {
                    LabeledContent("Events in the feed", value: "\(store.events.count)")
                    if let g = store.generated {
                        LabeledContent("Listings updated", value: g.formatted(date: .abbreviated, time: .shortened))
                    }
                } footer: {
                    Text("Listings are gathered every night from venues, the city and organisers across the Alpes-Maritimes.")
                }

                Section {
                    ShareLink(item: Self.storeURL,
                              subject: Text("What's On: Nice & Nearby"),
                              message: Text("Everything on in Nice and around, in one free app."),
                              preview: SharePreview("What's On: Nice & Nearby", image: Self.icon)) {
                        HStack(spacing: 14) {
                            Image(systemName: "square.and.arrow.up")
                                .font(.system(size: 18, weight: .bold))
                                .frame(width: 44, height: 44)
                                .overlay(Rectangle().stroke(Theme.ink, lineWidth: 1.5))
                            VStack(alignment: .leading, spacing: 3) {
                                Text("Share the app").font(Theme.font(17, .bold, relativeTo: .headline))
                                Text("For the friend who always asks what's on.")
                                    .font(Theme.font(14, relativeTo: .subheadline))
                                    .foregroundStyle(Theme.muted)
                                    .multilineTextAlignment(.leading)
                            }
                            Spacer(minLength: 0)
                        }
                        .foregroundStyle(Theme.ink)
                        .padding(.vertical, 6)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
            }
            .navigationTitle("More")
            .task { status = await Notifications.status() }
            // Back from Settings: say what is true now.
            .onChange(of: phase) { _, now in
                if now == .active { Task { status = await Notifications.status() } }
            }
            .onChange(of: reminders) { _, on in
                Task {
                    if on { _ = await Notifications.requestPermission(); for e in store.upcomingSaved { await Notifications.scheduleReminder(for: e) } }
                    else { Notifications.cancelAllReminders(store.saved) }
                    status = await Notifications.status()
                }
            }
            .onChange(of: home) { _, town in
                store.setHome(town.isEmpty ? nil : town)
                Task { await Notifications.planWeekend(from: store.events) }
            }
            .onChange(of: weekend) { _, on in
                Task {
                    if on { _ = await Notifications.requestPermission() }
                    await Notifications.planWeekend(from: store.events)
                    status = await Notifications.status()
                }
            }
        }
    }
}
