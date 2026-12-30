import Foundation

/// The town chosen on the welcome screen or in More. Nice until then; an empty
/// value means the whole coast.
enum HomeTown {
    static let key = "home.town"
    static var name: String { UserDefaults.standard.string(forKey: key) ?? "Nice" }
    static var selection: Set<String> { name.isEmpty ? [] : [name] }
    /// No town ticked means every real town: an online talk isn't on the coast.
    /// Online events are still there under "Online" in the town list.
    static func matches(_ e: Event, _ towns: Set<String>) -> Bool {
        towns.isEmpty ? e.town != "Online" : towns.contains(e.town)
    }
}
