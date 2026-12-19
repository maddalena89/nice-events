import SwiftUI
import UserNotifications

struct SavedScreen: View {
    @Environment(EventStore.self) private var store

    var body: some View {
        NavigationStack {
            ScrollView {
                LazyVStack(spacing: 0) {
                    let items = store.upcomingSaved
                    if items.isEmpty {
                        EmptyNote(text: "Tap the heart on any event to keep it here. It stays on this phone only, and you'll get a reminder before it starts.")
                    } else {
                        ForEach(items) { e in
                            NavigationLink(value: e) { EventRow(event: e, showDate: true) }.buttonStyle(.plain)
                        }
                    }
                }
            }
            .background(Theme.paper)
            .navigationTitle("Saved")
            .navigationDestination(for: Event.self) { EventDetail(event: $0) }
        }
    }
}

struct SettingsScreen: View {
    @Environment(EventStore.self) private var store
    @AppStorage(Notifications.remindersKey) private var reminders = true
    @AppStorage(Notifications.weekendKey) private var weekend = false
    @AppStorage(CalendarSync.key) private var calendarSync = true
    @AppStorage(HomeTown.key) private var home = "Nice"
    @State private var status: UNAuthorizationStatus = .notDetermined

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
                } header: {
                    Text("Notifications")
                } footer: {
                    Text(status == .denied
                         ? "Notifications are off for this app in the iPhone's Settings."
                         : calendarSync
                            ? "Your calendar already alerts you for saved events; this reminder is only used when an event couldn't go into the calendar. The Friday note lists what's on in your town that weekend."
                            : "Reminders come 2 hours before (or at 9:00 on the day for all-day events). The Friday note lists what's on in your town that weekend.")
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
            }
            .navigationTitle("More")
            .task { status = await Notifications.status() }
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
