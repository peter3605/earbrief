import XCTest
@testable import Earbrief

final class LinkTokenTests: XCTestCase {
    let token = "abcDEF123_-abcDEF123_-abcDEF123_-abcDEF123_"

    func testEmailedURL() {
        XCTAssertEqual(LinkToken.extract(from: "https://earbrief.peterho.dev/signin/confirm?t=\(token)"), token)
        XCTAssertEqual(LinkToken.extract(from: "http://localhost:8000/signin/confirm?t=\(token)"), token)
    }

    func testEarbriefHostedURL() {
        XCTAssertEqual(LinkToken.extract(from: "earbrief://earbrief/open?t=\(token)"), token)
    }

    func testBareToken() {
        XCTAssertEqual(LinkToken.extract(from: token), token)
    }

    func testWhitespaceAroundEither() {
        XCTAssertEqual(LinkToken.extract(from: "  \n\(token)\t "), token)
        XCTAssertEqual(
            LinkToken.extract(from: " \nhttps://x.example/signin/confirm?t=\(token)\n"), token)
    }

    func testURLWithNoT() {
        XCTAssertNil(LinkToken.extract(from: "https://earbrief.peterho.dev/signin/confirm"))
        XCTAssertNil(LinkToken.extract(from: "https://earbrief.peterho.dev/signin/confirm?x=\(token)"))
        XCTAssertNil(LinkToken.extract(from: "https://earbrief.peterho.dev/signin/confirm?t="))
    }

    func testJunk() {
        XCTAssertNil(LinkToken.extract(from: ""))
        XCTAssertNil(LinkToken.extract(from: "   "))
        XCTAssertNil(LinkToken.extract(from: "hello"))
        XCTAssertNil(LinkToken.extract(from: "not a link at all, really"))
        XCTAssertNil(LinkToken.extract(from: String(repeating: "a", count: 201)))
        XCTAssertNil(LinkToken.extract(from: "https://example.com/other?t=\(token)"))
    }
}
