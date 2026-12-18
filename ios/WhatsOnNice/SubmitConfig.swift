import Foundation

/// Where "Add an event" sends things: the same Supabase review queue as the
/// website form. The key is the PUBLISHABLE one already in the site page: row
/// security only lets it INSERT an unapproved submission, never read or edit.
/// Owner-only keys (sb_secret_) must never go in the app.
enum SubmitConfig {
    static let endpoint = URL(string: "https://oakujpknuiqlvstpmuhk.supabase.co/rest/v1/submissions")!
    static let publishableKey = "sb_publishable_qCm-O2I3uUxCHXKWuK2P8A_eqDf9n67"
}
