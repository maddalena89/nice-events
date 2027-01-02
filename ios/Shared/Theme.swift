import SwiftUI
import UIKit

/// The website's colour tokens (templates/index.html.jinja :root), light and
/// dark, so the app reads as the same publication.
enum Theme {
    static let paper = dynamic(light: 0xF4F2ED, dark: 0x0F0F0E)
    static let ink = dynamic(light: 0x0E0E0E, dark: 0xF1EFE9)
    static let accent = dynamic(light: 0x1F3BFF, dark: 0x3B55FF)       // fills
    static let accentText = dynamic(light: 0x1F3BFF, dark: 0x8A9BFF)   // blue as text
    static let muted = dynamic(light: 0x6B675F, dark: 0xA19C92)
    static let softInk = dynamic(light: 0x4A463F, dark: 0xD2CDC3)
    static let rule = dynamic(light: 0xD8D4CB, dark: 0x2E2D2A)
    static let field = dynamic(light: 0xFFFFFF, dark: 0x1A1A18)
    static let fieldLine = dynamic(light: 0xDCD8CF, dark: 0x3A3935)
    /// The one red: a last day.
    static let alert = dynamic(light: 0xC8201A, dark: 0xFF6B5E)
    static let hover = dynamic(light: 0xE8E5DE, dark: 0x1E1D1B)

    private static func dynamic(light: UInt32, dark: UInt32) -> Color {
        Color(UIColor { $0.userInterfaceStyle == .dark ? UIColor(hex: dark) : UIColor(hex: light) })
    }

    /// Helvetica Neue like the site, but scaling with the reader's text size.
    static func font(_ size: CGFloat, _ weight: Weight = .regular, relativeTo style: Font.TextStyle = .body) -> Font {
        .custom(weight.name, size: size, relativeTo: style)
    }

    enum Weight {
        case regular, medium, bold, heavy
        var name: String {
            switch self {
            case .regular: "HelveticaNeue"
            case .medium: "HelveticaNeue-Medium"
            case .bold: "HelveticaNeue-Bold"
            case .heavy: "HelveticaNeue-CondensedBlack"
            }
        }
    }
}

extension UIColor {
    convenience init(hex: UInt32) {
        self.init(red: CGFloat((hex >> 16) & 0xFF) / 255,
                  green: CGFloat((hex >> 8) & 0xFF) / 255,
                  blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
    }
}

/// Small uppercase label used for categories and section kickers.
struct Kicker: View {
    let text: String
    var color: Color = Theme.muted
    var body: some View {
        Text(text.uppercased())
            .font(Theme.font(11, .bold, relativeTo: .caption2))
            .tracking(0.8)
            .foregroundStyle(color)
    }
}

/// The site's square-cornered pill buttons.
struct BoxButtonStyle: ButtonStyle {
    var filled = false
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(Theme.font(15, .bold, relativeTo: .subheadline))
            .padding(.horizontal, 14)
            .frame(minHeight: 44)
            .foregroundStyle(filled ? Color.white : Theme.ink)
            .background(filled ? Theme.accent : Theme.field)
            .overlay(Rectangle().stroke(filled ? Color.clear : Theme.fieldLine, lineWidth: 1))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}
