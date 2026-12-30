import Foundation
import WidgetKit

/// Copies what the widgets need into the folder they share with the app. The
/// app keeps reading its own copy, so nothing already saved has to move.
enum WidgetBridge {
    static func publish(saved: [Event]) {
        guard let shared = AppGroup.defaults, let data = try? JSONEncoder().encode(saved) else { return }
        guard shared.data(forKey: AppGroup.savedKey) != data || shared.string(forKey: AppGroup.townKey) != HomeTown.name else { return }
        shared.set(data, forKey: AppGroup.savedKey)
        shared.set(HomeTown.name, forKey: AppGroup.townKey)
        WidgetCenter.shared.reloadAllTimelines()
    }

    static func publish(feed data: Data) async {
        // 1.2 MB to disk: not on the thread that draws the screen.
        await Task.detached(priority: .utility) {
            guard let file = AppGroup.feedFile, (try? data.write(to: file, options: .atomic)) != nil else { return }
            WidgetCenter.shared.reloadAllTimelines()
        }.value
    }
}
