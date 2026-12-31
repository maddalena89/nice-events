import SwiftUI
import UIKit

/// The blue town in "What's on in NICE" is a slot machine, like on the phone
/// site: drag it up or down and let go, or tap to pull the lever. Unlike the
/// site, where the reel is only a game, here the list follows the town it
/// lands on.
struct TownReel: View {
    @Environment(EventStore.self) private var store
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// Short names only (the site's list): it's a game, and a long name would
    /// have to shrink. The right-hand side is the town as the listings spell it.
    static let towns: [(label: String, town: String)] = [
        ("Nice", "Nice"), ("Antibes", "Antibes"), ("Menton", "Menton"), ("Cannes", "Cannes"),
        ("Èze", "Èze"), ("Vence", "Vence"), ("Monaco", "Monaco"), ("Grasse", "Grasse"),
        ("Biot", "Biot"), ("Sospel", "Sospel"), ("Cagnes", "Cagnes-sur-Mer"),
    ]

    let fontSize: CGFloat
    let tracking: CGFloat
    /// Width available for the town on the heading's second line.
    let room: CGFloat
    var color: Color = Theme.accent
    /// A fixed window width (the welcome screen's white box) instead of hugging the name.
    var fill: CGFloat? = nil
    /// Spins once by itself when the listings arrive, to show that it moves.
    var attract = false

    @State private var pos: Double = 0          // continuous slot index
    @State private var dragStart: Double?
    @State private var moved: CGFloat = 0
    @State private var spin: Task<Void, Never>?
    @State private var landed = 0
    @State private var attracted = false

    /// Only towns with something on in the next 30 days: a reel that stops on
    /// an empty list is a broken game. Falls back to all of them before the
    /// feed has loaded.
    static func available(_ store: EventStore) -> [(label: String, town: String)] {
        let busy = towns.filter { store.busyTowns.contains($0.town) }
        return busy.isEmpty ? towns : busy
    }
    private var reel: [(label: String, town: String)] { Self.available(store) }
    private var n: Int { reel.count }
    /// Distance between names on the reel: wider than a line so the name above
    /// never peeks into the (accent-tall) window.
    private var lineH: CGFloat { fontSize * 1.3 }
    /// The window is taller than one slot so accents (the È of Èze) aren't cut.
    private var windowH: CGFloat { fontSize * 1.18 }
    private var slot: Int { Self.wrap(Int(pos.rounded()), n) }

    var body: some View {
        let i = Int(pos.rounded(.down))
        let f = CGFloat(pos - Double(i))
        // The window narrows and widens between names, so "ON IN" stays tight.
        let w = width(i) + (width(i + 1) - width(i)) * f

        ZStack(alignment: .topLeading) {
            ForEach(i - 1 ... i + 2, id: \.self) { k in
                label(k)
                    .offset(y: (CGFloat(k) - CGFloat(pos)) * lineH)
            }
        }
        .frame(width: fill ?? w, height: windowH, alignment: .topLeading)
        .clipped()
        .contentShape(Rectangle())
        .highPriorityGesture(drag)   // wins over the page scrolling
        .sensoryFeedback(.selection, trigger: slot)
        .sensoryFeedback(.impact(weight: .medium), trigger: landed)
        .onAppear(perform: syncFromStore)
        .task(id: store.busyTowns.isEmpty) {
            guard attract, !attracted, !store.busyTowns.isEmpty else { return }
            try? await Task.sleep(for: .milliseconds(700))
            guard !Task.isCancelled, spin == nil, dragStart == nil, landed == 0 else { return }
            attracted = true
            syncFromStore()
            spinTo(pos.rounded() + Double(n), seconds: 1.5)   // once round, back to the same town
        }
        .onChange(of: store.towns) { if spin == nil && dragStart == nil { syncFromStore() } }
        .accessibilityElement()
        .accessibilityLabel(reel[slot].label)
        .accessibilityHint("Swipe up or down to change town")
        .accessibilityAdjustableAction { dir in
            let step = dir == .increment ? 1.0 : -1.0
            pos = (pos.rounded() + step)
            land()
        }
    }

    // MARK: drawing

    private func label(_ k: Int) -> some View {
        let name = reel[Self.wrap(k, n)].label.uppercased()
        let s = scale(Self.wrap(k, n))
        return Text(name + "\u{00A0}")   // keeps the last letter whole despite the tight tracking
            .font(.custom("HelveticaNeue-Bold", fixedSize: fontSize))
            .tracking(tracking)
            .foregroundStyle(color)
            .fixedSize()
            .scaleEffect(s, anchor: baselineAnchor)   // shrink towards the baseline, so it stays level with "ON IN"
            .frame(height: windowH, alignment: .bottomLeading)
    }

    /// Where the baseline sits inside the text's box, as a fraction of its height.
    private var baselineAnchor: UnitPoint {
        let f = UIFont(name: "HelveticaNeue-Bold", size: fontSize)!
        return UnitPoint(x: 0, y: f.ascender / f.lineHeight)
    }

    private static let measureFont = UIFont(name: "HelveticaNeue-Bold", size: 100)!

    private func naturalWidth(_ idx: Int) -> CGFloat {
        let name = reel[idx].label.uppercased() as NSString
        let w = name.size(withAttributes: [.font: Self.measureFont]).width * fontSize / 100
        return w + tracking * CGFloat(name.length - 1)
    }

    /// Long names shrink to fit the line, as on the site.
    private func scale(_ idx: Int) -> CGFloat { min(1, room / naturalWidth(idx)) }
    private func width(_ k: Int) -> CGFloat { let idx = Self.wrap(k, n); return naturalWidth(idx) * scale(idx) }

    static func wrap(_ k: Int, _ n: Int) -> Int { ((k % n) + n) % n }

    // MARK: interaction

    private var drag: some Gesture {
        DragGesture(minimumDistance: 0)
            .onChanged { v in
                if dragStart == nil { spin?.cancel(); spin = nil; dragStart = pos; moved = 0 }
                moved = max(moved, abs(v.translation.height))
                pos = dragStart! - Double(v.translation.height / lineH)
            }
            .onEnded { v in
                defer { dragStart = nil }
                if moved < 6 {
                    // A tap pulls the lever: a long spin to a random town.
                    spinTo(pos.rounded() + 6 + Double(Int.random(in: 0..<9)), seconds: 1.3)
                } else {
                    let fling = -Double((v.predictedEndTranslation.height - v.translation.height) / lineH) * 0.6
                    spinTo((pos + fling).rounded(), seconds: min(1.4, 0.42 + abs(fling) * 0.09))
                }
            }
    }

    private func spinTo(_ target: Double, seconds: Double) {
        spin?.cancel()
        if reduceMotion { pos = target; land(); return }
        let from = pos
        spin = Task { @MainActor in
            let start = Date()
            while !Task.isCancelled {
                let t = min(1, Date().timeIntervalSince(start) / seconds)
                // The site's ease: overshoots a little and settles back, like a reel.
                let c = 1.35, u = t - 1
                pos = from + (target - from) * (1 + (c + 1) * u * u * u + c * u * u)
                if t >= 1 { break }
                try? await Task.sleep(for: .milliseconds(8))
            }
            if !Task.isCancelled { spin = nil; land() }
        }
    }

    /// The reel stopped: the list now shows that town.
    private func land() {
        pos = Double(Self.wrap(Int(pos.rounded()), n)) + Double(n * 4)   // keep the number small
        landed += 1
        store.towns = [reel[slot].town]
    }

    /// Picked from the Towns list instead: show it on the reel without spinning.
    private func syncFromStore() {
        guard store.towns.count == 1, let t = store.towns.first,
              let idx = reel.firstIndex(where: { $0.town == t }) else { return }
        if slot != idx { pos = Double(idx + n * 4) }
    }

    /// Whether the reel can show the current selection at all.
    static func shows(_ store: EventStore) -> Bool {
        store.towns.count == 1 && available(store).contains { $0.town == store.towns.first }
    }
}
