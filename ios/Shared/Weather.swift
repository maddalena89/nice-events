import Foundation

/// The forecast for Nice, one mark per day, beside each day's heading — the
/// same marks the site draws (niceevents/weather.py), from the same free
/// Open-Meteo forecast. The request is for Nice's fixed coordinates only:
/// nothing about the person or their location goes with it. 16 days is as far
/// as the free forecast reaches; later days simply get no mark.
enum Weather {
    private static let url = URL(string:
        "https://api.open-meteo.com/v1/forecast?latitude=43.70&longitude=7.27&daily=weather_code&timezone=Europe%2FParis&forecast_days=16")!
    private static let cacheKey = "weather.v1"

    /// WMO weather code → one of the site's marks (weather.py `kind`).
    static func kind(_ code: Int) -> String? {
        switch code {
        case 0, 1: "sun"
        case 2: "part"
        case 3: "cloud"
        case 45, 48: "fog"
        case 51...67, 80...82: "rain"
        case 71...77, 85, 86: "snow"
        case 95...99: "storm"
        default: nil
        }
    }

    static func symbol(_ kind: String) -> String {
        switch kind {
        case "sun": "sun.max"
        case "part": "cloud.sun"
        case "cloud": "cloud"
        case "fog": "cloud.fog"
        case "rain": "cloud.rain"
        case "snow": "cloud.snow"
        default: "cloud.bolt"
        }
    }

    static func label(_ kind: String) -> String {
        switch kind {
        case "sun": "Sunny"
        case "part": "Partly cloudy"
        case "cloud": "Cloudy"
        case "fog": "Fog"
        case "rain": "Rain"
        case "snow": "Snow"
        default: "Storms"
        }
    }

    static var cached: [String: String] {
        UserDefaults.standard.dictionary(forKey: cacheKey) as? [String: String] ?? [:]
    }

    /// {"2026-11-12": "sun", ...}; keeps the last good forecast if offline.
    static func fetch() async -> [String: String]? {
        struct Resp: Decodable { struct Daily: Decodable { let time: [String]; let weather_code: [Int?] }; let daily: Daily }
        guard let (data, _) = try? await URLSession.shared.data(from: url),
              let r = try? JSONDecoder().decode(Resp.self, from: data) else { return nil }
        var out: [String: String] = [:]
        for (day, code) in zip(r.daily.time, r.daily.weather_code) {
            if let c = code, let k = kind(c) { out[day] = k }
        }
        UserDefaults.standard.set(out, forKey: cacheKey)
        return out
    }
}
