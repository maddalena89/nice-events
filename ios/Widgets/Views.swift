import WidgetKit
import SwiftUI

/// Shown in the widget gallery before there is anything real. Invented, so
/// they name no venue.
enum Sample {
    static var items: [WidgetItem] { make([("Jazz in the old town", 1, "21:00"), ("Open-air tango", 2, "19:30"), ("Flea market", 4, "09:00")]) }
    static var concerts: [WidgetItem] { make([("Jazz in the old town", 1, "21:00"), ("Baroque by candlelight", 2, "19:30"), ("Brass band", 4, "17:00")]) }

    private static func make(_ rows: [(String, Int, String)]) -> [WidgetItem] {
        let t = Day.today
        return rows.map {
            WidgetItem(id: $0.0, slug: "", title: $0.0, day: Day.offset($0.1, from: t), time: $0.2, place: "Nice", until: false, today: t)
        }
    }
    static var evening: Evening {
        let t = Day.today
        let rows = concerts.map { WidgetItem(id: $0.id, slug: "", title: $0.title, day: t, time: $0.time, place: $0.place, until: false, today: t) }
        return Evening(isTomorrow: false, day: WeekendDay(day: t, count: 3, items: rows))
    }
    static var weekend: Weekend {
        let days = Day.weekend
        let all = [days.lowerBound, days.upperBound].enumerated().map { i, d in
            WeekendDay(day: d, count: 8 + i, items: items.map {
                WidgetItem(id: $0.id + d, slug: "", title: $0.title, day: d, time: $0.time, place: $0.place, until: false, today: Day.today)
            })
        }
        return Weekend(count: 17, days: days.lowerBound == days.upperBound ? [all[0]] : all)
    }
}

private extension View {
    /// Widgets can't grow, so very large text stops where it would be cut.
    func widgetText() -> some View { dynamicTypeSize(...DynamicTypeSize.xLarge) }
}

private func place(_ town: String) -> String { town.isEmpty ? "on the coast" : "in \(town)" }

private struct Note: View {
    let title: String, text: String
    var color = Theme.ink, soft = Theme.softInk
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Spacer(minLength: 0)
            Text(title).font(Theme.font(20, .bold)).foregroundStyle(color).minimumScaleFactor(0.7)
            Text(text).font(Theme.font(13)).foregroundStyle(soft).minimumScaleFactor(0.8)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
        .widgetText()
    }
}

/// "Sat 21:00" beside a title, with the place under it where there is room.
private struct Row: View {
    let item: WidgetItem
    var when: String?
    var width: CGFloat = 74
    var showPlace = true
    var ink = Theme.ink, soft = Theme.muted, time = Theme.accentText
    var body: some View {
        Link(destination: item.url) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(when ?? item.when).font(Theme.font(13, .bold)).foregroundStyle(time).monospacedDigit()
                    .lineLimit(1).minimumScaleFactor(width < 60 ? 1 : 0.7).frame(width: width, alignment: .leading)
                VStack(alignment: .leading, spacing: 1) {
                    Text(item.title).font(Theme.font(14, .medium)).foregroundStyle(ink).lineLimit(1)
                    if showPlace { Text(item.place).font(Theme.font(12)).foregroundStyle(soft).lineLimit(1) }
                }
                Spacer(minLength: 0)
            }
            .accessibilityElement(children: .combine)
        }
    }
}

// MARK: saved

struct SavedView: View {
    let items: [WidgetItem]
    let family: WidgetFamily

    var body: some View {
        if let first = items.first {
            switch family {
            case .accessoryInline: Text("\(first.when) \(first.title)")
            case .accessoryRectangular: lockScreen(first)
            case .systemSmall: poster(first, date: 64, title: 15)
            case .systemMedium where items.count == 1: poster(first, date: 76, title: 17)
            case .systemMedium: medium(first)
            case _ where items.count == 1: poster(first, date: 170, title: 28)
            default: large(first)
            }
        } else if family == .accessoryInline {
            Text("Nothing saved yet")
        } else if family == .accessoryRectangular {
            Text("Nothing saved yet").font(.headline).frame(maxWidth: .infinity, alignment: .leading)
        } else {
            empty
        }
    }

    private func date(_ i: WidgetItem, size: CGFloat) -> some View {
        HStack(alignment: .center, spacing: size > 100 ? 12 : 6) {
            Text(i.number).font(.custom("HelveticaNeue-CondensedBlack", fixedSize: size)).tracking(-1)
                .foregroundStyle(Theme.ink).frame(height: size * 0.76)
            VStack(alignment: .leading, spacing: 1) {
                Text(i.weekday.uppercased()).foregroundStyle(Theme.accentText)
                Text(i.month.uppercased()).foregroundStyle(Theme.ink)
            }
            .font(.custom("HelveticaNeue-Bold", fixedSize: size > 100 ? 26 : 14)).lineLimit(1).minimumScaleFactor(0.6)
        }
        .widgetAccentable()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(i.weekday) \(i.number) \(i.month)")
    }

    private func words(_ i: WidgetItem, _ size: CGFloat, lines: Int) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(i.title).font(Theme.font(size, .bold)).foregroundStyle(Theme.ink).lineLimit(lines)
            Text(i.detail).font(Theme.font(12)).foregroundStyle(Theme.softInk).lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// One event on its own, whatever the size: the date big, the rest below.
    private func poster(_ i: WidgetItem, date size: CGFloat, title: CGFloat) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            date(i, size: size)
            Spacer(minLength: 6)
            words(i, title, lines: family == .systemMedium ? 2 : 3)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }

    private func medium(_ i: WidgetItem) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Link(destination: i.url) {
                HStack(alignment: .center, spacing: 14) {
                    date(i, size: 64).fixedSize()
                    words(i, 15, lines: 2)
                }
            }
            Spacer(minLength: 8)
            Rectangle().fill(Theme.ink).frame(height: 1)
            Spacer(minLength: 6)
            VStack(spacing: 6) { ForEach(items.dropFirst().prefix(2)) { Row(item: $0, showPlace: false) } }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }

    private func large(_ i: WidgetItem) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Link(destination: i.url) {
                VStack(alignment: .leading, spacing: 12) { date(i, size: 84); words(i, 20, lines: 2) }
            }
            Rectangle().fill(Theme.ink).frame(height: 1).padding(.vertical, 12)
            VStack(spacing: 10) { ForEach(items.dropFirst().prefix(4)) { Row(item: $0) } }
            Spacer(minLength: 0)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }

    private func lockScreen(_ i: WidgetItem) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(i.when).font(.headline).widgetAccentable()
            Text(i.title).font(.subheadline).lineLimit(2)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var empty: some View {
        VStack(alignment: .leading, spacing: 8) {
            VStack(alignment: .leading, spacing: -6) {
                Text("SAVE")
                Text("THE ") + Text("DATE").foregroundStyle(Theme.accentText)
            }
            .font(.custom("HelveticaNeue-Bold", fixedSize: family == .systemSmall ? 30 : family == .systemMedium ? 44 : 88)).tracking(-1.5)
            .foregroundStyle(Theme.ink).lineLimit(1).minimumScaleFactor(0.6)
            Spacer(minLength: 0)
            Text("Heart something in the app and it shows up here.")
                .font(Theme.font(family == .systemLarge ? 17 : 13)).foregroundStyle(Theme.softInk)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }
}

// MARK: tonight

/// Black day and night, like the sky it's about.
struct TonightView: View {
    let evening: Evening?
    let town: String
    let family: WidgetFamily

    static let ground = Color(UIColor(hex: 0x0F0F0E))
    private let ink = Color(UIColor(hex: 0xF1EFE9)), soft = Color(UIColor(hex: 0xA8A399)), blue = Color(UIColor(hex: 0x8A9BFF))
    private var name: String { evening?.isTomorrow == true ? "Tomorrow night" : "Tonight" }

    var body: some View {
        if let e = evening, let first = e.day.items.first {
            switch family {
            case .accessoryRectangular:
                VStack(alignment: .leading, spacing: 0) {
                    Text("\(name) \(first.time ?? "")").font(.headline).widgetAccentable().lineLimit(1).minimumScaleFactor(0.8)
                    Text(first.title).font(.subheadline).lineLimit(2)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            case .systemSmall: small(e, first)
            default: rows(e)
            }
        } else if family == .accessoryRectangular {
            Text(evening == nil ? "Couldn't load events" : "Quiet night").font(.headline).frame(maxWidth: .infinity, alignment: .leading)
        } else if evening == nil {
            Note(title: "Couldn't load events", text: "It tries again by itself.", color: ink, soft: soft)
        } else {
            Note(title: "Quiet night", text: "Nothing listed \(place(town)) this evening.", color: ink, soft: soft)
        }
    }

    private func heading(_ size: CGFloat) -> some View {
        Text(name.uppercased()).font(.custom("HelveticaNeue-CondensedBlack", fixedSize: size)).foregroundStyle(ink)
            .lineLimit(1).minimumScaleFactor(0.5).widgetAccentable()
    }

    private func small(_ e: Evening, _ i: WidgetItem) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            heading(32).frame(height: 28)
            Spacer(minLength: 4)
            HStack(alignment: .firstTextBaseline, spacing: 0) {
                Text(i.time ?? "").font(Theme.font(15, .bold)).foregroundStyle(blue)
                Spacer(minLength: 4)
                if e.day.count > 1 { Text("+\(e.day.count - 1) more").font(Theme.font(12)).foregroundStyle(soft) }
            }
            Text(i.title).font(Theme.font(15, .bold)).foregroundStyle(ink).lineLimit(3).minimumScaleFactor(0.85).padding(.top, 2)
            Text(i.place).font(Theme.font(12)).foregroundStyle(soft).lineLimit(1).padding(.top, 2)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }

    private func rows(_ e: Evening) -> some View {
        let large = family != .systemMedium
        let shown = e.day.top(large ? 6 : 3)
        return VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                heading(large ? 44 : 22)
                Spacer(minLength: 8)
                Text("\(e.day.count) on \(place(town))").font(Theme.font(12)).foregroundStyle(soft).lineLimit(1)
            }
            .frame(height: large ? 40 : 20)
            Rectangle().fill(ink).frame(height: 1).padding(.top, large ? 8 : 5)
            ForEach(shown) { i in
                Spacer(minLength: large ? 4 : 2).frame(maxHeight: 14)
                Row(item: i, when: i.time, width: 50, ink: ink, soft: soft, time: blue)
            }
            Spacer(minLength: 0)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }
}

// MARK: weekend

struct WeekendView: View {
    let weekend: Weekend?
    let town: String
    let weather: [String: String]
    let family: WidgetFamily

    private var title: String { "\(weekend?.isNext == true ? "Next" : "This") weekend \(place(town))" }

    var body: some View {
        if let w = weekend, w.count > 0 {
            switch family {
            case .systemSmall: small(w)
            case .systemMedium: medium(w)
            default: large(w)
            }
        } else if weekend == nil {
            Note(title: "Couldn't load events", text: "It tries again by itself.")
        } else {
            Note(title: "Quiet weekend", text: "Nothing listed \(place(town)) yet.")
        }
    }

    private func small(_ w: Weekend) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("\(w.count)").font(.custom("HelveticaNeue-CondensedBlack", fixedSize: 72)).tracking(-1)
                .foregroundStyle(Theme.accentText).frame(height: 55).widgetAccentable()
            Spacer(minLength: 6)
            Text("\(w.count == 1 ? "thing" : "things") on \(title.lowercasedFirst)")
                .font(Theme.font(15, .bold)).foregroundStyle(Theme.ink).lineLimit(3).minimumScaleFactor(0.8)
            Spacer(minLength: 6)
            HStack(spacing: 10) {
                ForEach(w.days) { d in
                    HStack(spacing: 3) { Text("\(d.name) \(d.number)"); mark(d) }
                }
            }
            .font(Theme.font(12)).foregroundStyle(Theme.softInk).lineLimit(1)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }

    @ViewBuilder private func mark(_ d: WeekendDay) -> some View {
        if let k = weather[d.day] { Image(systemName: Weather.symbol(k)).accessibilityLabel(Weather.label(k)) }
    }

    private func head(_ d: WeekendDay) -> some View {
        VStack(spacing: 5) {
            HStack(alignment: .firstTextBaseline, spacing: 5) {
                Text("\(d.name.uppercased()) \(d.number)").font(.custom("HelveticaNeue-CondensedBlack", fixedSize: 22)).foregroundStyle(Theme.ink)
                mark(d).font(.system(size: 12)).foregroundStyle(Theme.softInk)
                Spacer(minLength: 0)
                Text("\(d.count) on").font(Theme.font(12)).foregroundStyle(Theme.softInk)
            }
            Rectangle().fill(Theme.ink).frame(height: 1)
        }
        .widgetAccentable()
    }

    private func medium(_ w: Weekend) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Kicker(text: title, color: Theme.accentText).lineLimit(1)
            HStack(alignment: .top, spacing: 16) {
                ForEach(w.days) { d in
                    VStack(alignment: .leading, spacing: 6) {
                        head(d)
                        if w.days.count == 1 {
                            ForEach(d.top(3)) { Row(item: $0, when: $0.time ?? "All day", width: 50, showPlace: false) }
                        } else {
                            // A third one when the titles are short enough.
                            ViewThatFits(in: .vertical) { lines(d.top(3)); lines(d.top(2)) }
                        }
                        Spacer(minLength: 0)
                    }
                    .frame(maxWidth: .infinity)
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }

    private func lines(_ items: [WidgetItem]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(items) { i in
                Link(destination: i.url) {
                    (Text(i.time.map { $0 + " " } ?? "").font(Theme.font(13, .bold)).foregroundStyle(Theme.accentText)
                        + Text(i.title).font(Theme.font(13)).foregroundStyle(Theme.ink))
                        .lineLimit(2).multilineTextAlignment(.leading).frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
    }

    private func large(_ w: Weekend) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Kicker(text: title, color: Theme.accentText).lineLimit(1).padding(.bottom, 4)
            ForEach(w.days) { d in
                VStack(alignment: .leading, spacing: 5) {
                    head(d)
                    if d.items.isEmpty { Text("Nothing new listed.").font(Theme.font(13)).foregroundStyle(Theme.muted) }
                    ForEach(d.top(w.days.count == 1 ? 6 : 3)) { Row(item: $0, when: $0.time ?? "All day", width: 50) }
                }
                if d.id != w.days.last?.id { Spacer(minLength: 10) }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }
}

private extension String {
    var lowercasedFirst: String { prefix(1).lowercased() + dropFirst() }
}

// MARK: category

struct CategoryView: View {
    let key: String
    let town: String
    let items: [WidgetItem]?
    let family: WidgetFamily
    private let soft = Color.white.opacity(0.85)

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 5) {
                Image(systemName: Category.symbol(for: key)).font(.system(size: 12, weight: .bold)).accessibilityHidden(true)
                Kicker(text: Category.name(for: key), color: .white).lineLimit(1).minimumScaleFactor(0.7)
                Spacer(minLength: 0)
                if family != .systemSmall { Text(town.isEmpty ? "The coast" : town).font(Theme.font(12)).foregroundStyle(soft) }
            }
            .foregroundStyle(.white)
            .widgetAccentable()
            if let first = items?.first {
                if family == .systemSmall { small(first) } else { rows }
            } else {
                Note(title: items == nil ? "Couldn't load events" : "Nothing listed",
                     text: items == nil ? "It tries again by itself." : "In the next 30 days, \(place(town)).", color: .white, soft: soft)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetText()
    }

    private func small(_ i: WidgetItem) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Spacer(minLength: 6)
            Text(i.when).font(Theme.font(13, .bold)).foregroundStyle(soft)
            Text(i.title).font(Theme.font(17, .bold)).foregroundStyle(.white).lineLimit(3).minimumScaleFactor(0.85)
            Text(i.place).font(Theme.font(12)).foregroundStyle(soft).lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var rows: some View {
        let shown = (items ?? []).prefix(family == .systemMedium ? 3 : 7)
        return VStack(alignment: .leading, spacing: 0) {
            Rectangle().fill(.white).frame(height: 1).padding(.top, 6)
            ForEach(shown) { i in
                Spacer(minLength: 4)
                Row(item: i, width: 84, ink: .white, soft: soft, time: .white)
            }
            if shown.count < (family == .systemMedium ? 3 : 7) { Spacer(minLength: 0).layoutPriority(-1) }
        }
        .frame(maxHeight: .infinity, alignment: .top)
    }
}
