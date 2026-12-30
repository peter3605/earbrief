// EAR-B49: the theme's colours are the web's, its font is the bundled one, and no other file names
// a colour.
import SwiftUI
import XCTest
@testable import Earbrief

final class ThemeTests: XCTestCase {
    /// The `--name: #RRGGBB;` lines of the first `:root` block after `start`.
    private func tokens(_ css: String, after start: String.Index) throws -> [String: UInt32] {
        let root = try XCTUnwrap(css.range(of: ":root {", range: start..<css.endIndex))
        let end = try XCTUnwrap(css.range(of: "}", range: root.upperBound..<css.endIndex))
        var found: [String: UInt32] = [:]
        for line in css[root.upperBound..<end.lowerBound].split(separator: ";") {
            let parts = line.split(separator: ":").map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            guard parts.count == 2, let name = parts[0].split(whereSeparator: \.isNewline).last,
                  parts[1].hasPrefix("#"), let value = UInt32(parts[1].dropFirst(), radix: 16)
            else { continue }
            found[String(name)] = value
        }
        return found
    }

    func testEveryRoleHasTheWebTokensLightAndDarkValues() throws {
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "earbrief", withExtension: "css"))
        let css = try String(contentsOf: url, encoding: .utf8)
        let light = try tokens(css, after: css.startIndex)
        let media = try XCTUnwrap(css.range(of: "@media (prefers-color-scheme: dark)"))
        let dark = light.merging(try tokens(css, after: media.upperBound)) { _, new in new }
        for role in Theme.Role.allCases {
            XCTAssertEqual(light[role.token], role.values.light, "light \(role.token)")
            XCTAssertEqual(dark[role.token], role.values.dark, "dark \(role.token)")
        }
    }

    func testColoursFollowTheAppearance() {
        var red: CGFloat = 0
        for (style, expected) in [(UIUserInterfaceStyle.light, 0xFF), (.dark, 0x12)] {
            Theme.uiColor(.background)
                .resolvedColor(with: UITraitCollection(userInterfaceStyle: style))
                .getRed(&red, green: nil, blue: nil, alpha: nil)
            XCTAssertEqual(Int((red * 255).rounded()), expected)
        }
    }

    /// WCAG's contrast ratio of two opaque colours.
    private func contrast(_ first: UInt32, _ second: UInt32) -> Double {
        func luminance(_ hex: UInt32) -> Double {
            let channels = [16, 8, 0].map { shift -> Double in
                let value = Double((hex >> UInt32(shift)) & 0xFF) / 255
                return value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
        }
        let ordered = [luminance(first), luminance(second)].sorted()
        return (ordered[1] + 0.05) / (ordered[0] + 0.05)
    }

    func testPlaceholdersAndDisabledButtonsCanBeRead() {
        let pairs: [(Theme.Role, Theme.Role)] = [
            (Theme.placeholderRole, .background), (Theme.disabledTextRole, Theme.disabledFillRole),
        ]
        for (text, ground) in pairs {
            XCTAssertGreaterThanOrEqual(contrast(text.values.light, ground.values.light), 4.5, "light \(text)")
            XCTAssertGreaterThanOrEqual(contrast(text.values.dark, ground.values.dark), 4.5, "dark \(text)")
        }
    }

    func testTheMakingScreensMixRowStandsApartFromTheTabBarInDark() {
        let fill = Theme.mixRowFillRole.values, words = Theme.mixRowTextRole.values
        XCTAssertGreaterThanOrEqual(contrast(words.light, fill.light), 4.5)
        XCTAssertGreaterThanOrEqual(contrast(words.dark, fill.dark), 4.5)
        // The tab bar is `surface`.
        for bar in [Theme.Role.playerBackground, .surface] {
            XCTAssertNotEqual(fill.dark, bar.values.dark, "\(bar)")
        }
        // Light mode is as it was.
        XCTAssertEqual(fill.light, Theme.Role.playerBackground.values.light)
        XCTAssertEqual(words.light, Theme.Role.onPlayer.values.light)
    }

    func testSettingValuesUseOrdinaryDigits() {
        XCTAssertFalse(SettingRow.valueRole.isTabular)
        XCTAssertEqual(SettingRow.valueRole.spec.size, 16)
        XCTAssertEqual(SettingRow.valueRole.spec.weight, 600)
    }

    func testSectionKeys() {
        XCTAssertEqual(Theme.sectionRole("world"), .sectionWorld)
        XCTAssertEqual(Theme.sectionRole("business"), .sectionBusiness)
        XCTAssertEqual(Theme.sectionRole("tech"), .sectionTech)
        XCTAssertEqual(Theme.sectionRole("science"), .sectionScience)
        XCTAssertEqual(Theme.sectionRole("sports"), .sectionSports)
        for key in ["politics", "local", "weather", "", nil] {
            XCTAssertEqual(Theme.sectionRole(key), .sectionNone, key ?? "nil")
        }
    }

    func testTheFontResolvesAndEachWeightDrawsDifferently() throws {
        XCTAssertNotNil(UIFont(name: Theme.fontName, size: 20))
        var drawings: [Data] = []
        for weight: CGFloat in [400, 600, 700, 800] {
            let font = Theme.uiFont(size: 40, weight: weight)
            XCTAssertEqual(font.familyName, "Schibsted Grotesk")
            let image = UIGraphicsImageRenderer(size: CGSize(width: 400, height: 60)).image { _ in
                ("Harbour tide 1234" as NSString).draw(at: .zero, withAttributes: [.font: font])
            }
            drawings.append(try XCTUnwrap(image.pngData()))
        }
        XCTAssertEqual(Set(drawings).count, 4)
    }

    func testTimesUseFiguresOfOneWidth() {
        let font = Theme.uiFont(size: 20, weight: 600, tabular: true)
        let widths = Set(["1111", "8888", "0000"].map { ($0 as NSString).size(withAttributes: [.font: font]).width })
        XCTAssertEqual(widths.count, 1)
    }

    func testNoFileOutsideTheThemeNamesAColour() throws {
        let sources = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("Earbrief")
        let names = "red|green|blue|black|white|gray|yellow|orange|pink|purple|indigo|mint|teal|cyan|brown"
            + "|primary|secondary|tertiary|quaternary|accentColor|systemBackground|system[A-Z]\\w*"
        let banned = try NSRegularExpression(
            pattern: "(?<!Theme)\\.(\(names))\\b|\\b(UI|CG)?Color(\\(|\\.(?!clear\\b)\\w)|#[0-9A-Fa-f]{6}\\b|0x[0-9A-Fa-f]{6}\\b")
        let files = try XCTUnwrap(FileManager.default.enumerator(at: sources, includingPropertiesForKeys: nil))
        var scanned = 0
        for case let file as URL in files where file.pathExtension == "swift" && file.lastPathComponent != "Theme.swift" {
            scanned += 1
            let text = try String(contentsOf: file, encoding: .utf8)
            for (number, line) in text.components(separatedBy: "\n").enumerated() {
                let range = NSRange(line.startIndex..., in: line)
                XCTAssertNil(
                    banned.firstMatch(in: line, range: range), "\(file.lastPathComponent):\(number + 1) \(line)")
            }
        }
        XCTAssertGreaterThan(scanned, 20)
    }
}
