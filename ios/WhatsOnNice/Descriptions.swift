import Foundation

/// The whole text of an event, for its page.
///
/// The feed carries one line per event (`note`, 150 characters at most) so the
/// list stays light. When that line is not the whole story the event says
/// `more: 1`, and the text is in one of 64 small files beside the feed:
/// d/0.json … d/63.json, each `{fingerprint: text}`. Which file is plain
/// arithmetic on the fingerprint, the same as `site.desc_shard` and the
/// page's `shardOf` (tests/test_full_descriptions.py holds the three together).
///
/// The rule for every screen that shows an event on its own: the line is what
/// shows first, the text replaces it as soon as it is here, and the line stays
/// when the file cannot be had. Never the line alone when there is more.
actor Descriptions {
    static let shared = Descriptions()
    static let shards = 64
    static let base = URL(string: "https://whatsonnice.com/d/")!

    static func shard(of fingerprint: String) -> Int {
        fingerprint.utf16.reduce(0) { $0 + Int($1) } % shards
    }

    private var loaded: [Int: [String: String]] = [:]
    private var asking: [Int: Task<[String: String]?, Never>] = [:]

    /// nil when the event has no more to say, or the text could not be had.
    func text(for event: Event) async -> String? {
        guard event.hasMore else { return nil }
        let k = Self.shard(of: event.fingerprint)
        if let t = loaded[k]?[event.fingerprint] { return t }
        let task = asking[k] ?? Task { await Self.fetch(k) }
        asking[k] = task
        let part = await task.value
        asking[k] = nil
        if let part { loaded[k] = part }
        // No answer, or a newer feed than the file we got: what was kept last time.
        return part?[event.fingerprint] ?? Self.kept(k)?[event.fingerprint]
    }

    /// A new feed came in: its texts may have changed, so ask again.
    func forget() { loaded = [:] }

    private static func fetch(_ k: Int) async -> [String: String]? {
        var req = URLRequest(url: base.appendingPathComponent("\(k).json"))
        req.cachePolicy = .reloadRevalidatingCacheData
        req.timeoutInterval = 10
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              (resp as? HTTPURLResponse)?.statusCode == 200,
              let part = try? JSONDecoder().decode([String: String].self, from: data) else { return nil }
        if let file = file(k) { try? data.write(to: file, options: .atomic) }
        return part
    }

    private static func kept(_ k: Int) -> [String: String]? {
        guard let file = file(k), let data = try? Data(contentsOf: file) else { return nil }
        return try? JSONDecoder().decode([String: String].self, from: data)
    }

    private static func file(_ k: Int) -> URL? {
        guard let caches = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first else { return nil }
        let folder = caches.appendingPathComponent("descriptions", isDirectory: true)
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        return folder.appendingPathComponent("\(k).json")
    }

    /// One paragraph per line of the text, except where the organiser wrote a
    /// list: short lines with no full stop (prices, a line-up) stay under one
    /// another. The same rule as the site's event window.
    nonisolated static func paragraphs(_ text: String) -> [String] {
        var out: [String] = []
        var listy = false
        for raw in text.split(whereSeparator: \.isNewline) {
            let line = raw.trimmingCharacters(in: .whitespaces)
            guard !line.isEmpty else { continue }
            let short = line.count < 90 && !".!?…»”\"".contains(line.last!)
            if short && listy, !out.isEmpty { out[out.count - 1] += "\n" + line } else { out.append(line) }
            listy = short
        }
        return out
    }

    /// "Also on 26 Feb, 2 Apr" at the end of a line is the site's, not the
    /// organiser's: it goes on a line of its own, under either text.
    nonisolated static func split(_ note: String) -> (text: String, again: String?) {
        guard let r = note.range(of: #"\s*·\s*(?=(Also|Aussi)\b)"#, options: .regularExpression) else { return (note, nil) }
        return (String(note[..<r.lowerBound]), String(note[r.upperBound...]))
    }
}
