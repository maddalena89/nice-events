import SwiftUI
import BackgroundTasks
import UserNotifications

/// Receives taps on notifications. A reminder carries the event's slug, so the
/// tap lands on that event's page rather than just opening the app.
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    @MainActor static var store: EventStore? {
        didSet { if let slug = tapped { tapped = nil; store?.open(slug: slug) } }
    }
    /// A tap that started the app, before there was a store to hand it to.
    @MainActor private static var tapped: String?

    func application(_ app: UIApplication, didFinishLaunchingWithOptions o: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func userNotificationCenter(_ c: UNUserNotificationCenter, didReceive r: UNNotificationResponse) async {
        guard let slug = r.notification.request.content.userInfo["slug"] as? String else { return }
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

    var body: some View {
        @Bindable var store = store
        TabView(selection: $store.tab) {
            FeedScreen()
                .tabItem { Label("What's on", systemImage: "list.bullet") }
                .tag(EventStore.Tab.feed)
            MapScreen()
                .tabItem { Label("Map", systemImage: "map") }
                .tag(EventStore.Tab.map)
            SavedScreen()
                .tabItem { Label("Saved", systemImage: "heart") }
                .tag(EventStore.Tab.saved)
            SettingsScreen()
                .tabItem { Label("More", systemImage: "ellipsis") }
                .tag(EventStore.Tab.more)
        }
        .sheet(isPresented: $store.showAdd) { AddEventSheet() }
    }
}

#if DEBUG
/// Test builds only: `-shot detail` (or map, saved, more, add, filters) opens
/// that screen straight away, so App Store screenshots can be taken without
/// tapping. Never compiled into the App Store build.
enum ScreenshotMode {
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
            store.dateFilter = .weekend
        case "map": store.tab = .map
        case "saved": store.tab = .saved
        case "more": store.tab = .more
        case "add": store.tab = .more; store.showAdd = true
        case "weekend": store.dateFilter = .weekend
        default: break
        }
    }
}
#endif
