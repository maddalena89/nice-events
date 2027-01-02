import SwiftUI
import BackgroundTasks
import UserNotifications

/// Receives taps on notifications. A reminder carries the event's slug, so the
/// tap lands on that event's page; the Friday note opens the weekend page.
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    @MainActor static var store: EventStore? {
        didSet {
            if let slug = tapped { tapped = nil; store?.open(slug: slug) }
            if tappedWeekend { tappedWeekend = false; store?.openWeekend() }
        }
    }
    /// A tap that started the app, before there was a store to hand it to.
    @MainActor private static var tapped: String?
    @MainActor private static var tappedWeekend = false

    func application(_ app: UIApplication, didFinishLaunchingWithOptions o: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func userNotificationCenter(_ c: UNUserNotificationCenter, didReceive r: UNNotificationResponse) async {
        let info = r.notification.request.content.userInfo
        // A note planned by an older version has no page in it, only its name.
        if info["page"] as? String == "weekend" || r.notification.request.identifier == Notifications.weekendID {
            await MainActor.run {
                if let store = AppDelegate.store { store.openWeekend() } else { AppDelegate.tappedWeekend = true }
            }
            return
        }
        guard let slug = info["slug"] as? String else { return }
        await MainActor.run {
            if let store = AppDelegate.store { store.open(slug: slug) } else { AppDelegate.tapped = slug }
        }
    }

    /// Show reminders even while the app is open.
    func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification) async -> UNNotificationPresentationOptions {
        [.banner, .sound]
    }
}

@main
struct WhatsOnNiceApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @State private var store = EventStore()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(store)
                .tint(Theme.accent)
                .onOpenURL { if let link = WidgetLink($0) { store.open(link) } }
                .task {
                    AppDelegate.store = store
                    await store.refresh()
                    #if DEBUG
                    ScreenshotMode.apply(to: store)
                    #endif
                }
        }
        .onChange(of: phase) { _, now in
            if now == .background { Notifications.scheduleBackgroundRefresh() }
            if now == .active { Task { await store.refresh() } }
        }
        .backgroundTask(.appRefresh(Notifications.refreshTaskID)) {
            // Re-read the feed overnight so Friday's weekend note is built from
            // fresh listings even if the app hasn't been opened all week.
            await Notifications.backgroundRefresh()
            Notifications.scheduleBackgroundRefresh()
        }
    }
}

struct RootView: View {
    @Environment(EventStore.self) private var store
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @AppStorage(Welcome.seenKey) private var seen = false
    @State private var finished = false

    private var firstTime: Bool {
        #if DEBUG
        if let p = ScreenshotMode.welcomePage { return p >= 0 }
        #endif
        return !seen
    }

    private var welcome: some View {
        #if DEBUG
        WelcomeScreen(done: finishWelcome, page: max(0, ScreenshotMode.welcomePage ?? 0))
        #else
        WelcomeScreen(done: finishWelcome)
        #endif
    }

    var body: some View {
        // The introduction replaces the tabs rather than covering them, so it
        // is the first thing drawn and the list never flashes behind it.
        ZStack {
            if firstTime && !finished { welcome.transition(.move(edge: .bottom)) } else {
                // Over the tabs, not a sheet: a sheet can't open while another
                // is still closing, and the tap would be lost.
                tabs.accessibilityHidden(store.showWeekend)
                if store.showWeekend {
                    WeekendScreen()
                        .transition(reduceMotion ? .opacity : .move(edge: .bottom))
                        .zIndex(1)
                }
            }
        }
        .background(Theme.paper.ignoresSafeArea())
    }

    private var tabs: some View {
        @Bindable var store = store
        return TabView(selection: $store.tab) {
            FeedScreen()
                .tabItem { Label("What's on", systemImage: "list.bullet") }
                .tag(EventStore.Tab.feed)
            PlacesScreen()
                .tabItem { Label("Places", systemImage: "map") }
                .tag(EventStore.Tab.map)
            OngoingScreen()
                .tabItem { Label("Ongoing", systemImage: "hourglass") }
                .tag(EventStore.Tab.ongoing)
            SavedScreen()
                .tabItem { Label("Saved", systemImage: "heart") }
                .tag(EventStore.Tab.saved)
            SettingsScreen()
                .tabItem { Label("More", systemImage: "ellipsis") }
                .tag(EventStore.Tab.more)
        }
        .sheet(isPresented: $store.showAdd) { AddEventSheet() }
        .fullScreenCover(isPresented: $store.showWelcome) { welcome }
    }

    private func finishWelcome() {
        store.tab = .feed
        store.showWelcome = false
        withAnimation(.snappy(duration: 0.4)) { finished = true; seen = true }
    }
}

#if DEBUG
/// Test builds only: `-shot detail` (or map, saved, more, add, filters) opens
/// that screen straight away, so App Store screenshots can be taken without
/// tapping. Never compiled into the App Store build.
enum ScreenshotMode {
    /// nil: no `-shot`, behave normally. -1: another screen, so no welcome.
    static var welcomePage: Int? {
        let args = ProcessInfo.processInfo.arguments
        guard let i = args.firstIndex(of: "-shot"), i + 1 < args.count else { return nil }
        return args[i + 1].hasPrefix("welcome") ? (Int(args[i + 1].dropFirst(7)) ?? 1) - 1 : -1
    }

    @MainActor static func apply(to store: EventStore) {
        let args = ProcessInfo.processInfo.arguments
        guard let i = args.firstIndex(of: "-shot"), i + 1 < args.count else { return }
        switch args[i + 1] {
        case "detail":
            if let e = store.events.first(where: { $0.slug == "leonard-vinci" })
                ?? store.sections.first?.events.first { store.feedPath = [e] }
        case let s where s.hasPrefix("event:"): store.open(slug: String(s.dropFirst(6)))
        case let s where s.hasPrefix("category:"):
            store.showCategory(String(s.dropFirst(9)))
            store.dateFilters = [.weekend]
        case "map": store.tab = .map
        case "today": store.dateFilters = [.today]
        case "maptoday": store.tab = .map
        case "map30": store.mapDates = [.next30]; store.tab = .map
        case "mapempty": store.categories = ["business"]; store.tab = .map
        case "ongoing": store.tab = .ongoing
        case let s where s.hasPrefix("from:"): store.dateFilters = [.from(Day.offset(Int(s.dropFirst(5)) ?? 3))]
        case "several":
            store.dateFilters = [.today, .weekend]
            store.dateFilters.days = [Day.offset(6), Day.offset(8)]
            store.categories = ["concert", "danse", "scene"]
        case "saved": store.tab = .saved
        case "venues": store.placesMode = .list; store.tab = .map
        case "more": store.tab = .more
        case "add": store.tab = .more; store.showAdd = true
        case "weekend": store.dateFilters = [.weekend]
        case "friday": store.openWeekend()
        default: break
        }
    }
}
#endif
