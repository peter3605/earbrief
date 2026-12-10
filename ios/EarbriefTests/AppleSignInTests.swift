import XCTest
@testable import Earbrief

final class AppleSignInTests: XCTestCase {
    func testRawNonceIsThirtyTwoBytesOfURLSafeBase64() throws {
        let raw = AppleSignIn.rawNonce()
        XCTAssertNil(raw.range(of: #"[^A-Za-z0-9_-]"#, options: .regularExpression))
        var padded = raw.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        while padded.count % 4 != 0 { padded += "=" }
        let data = try XCTUnwrap(Data(base64Encoded: padded))
        XCTAssertEqual(data.count, 32)
    }

    func testTwoNoncesDiffer() {
        XCTAssertNotEqual(AppleSignIn.rawNonce(), AppleSignIn.rawNonce())
    }

    func testHashIsLowercaseSHA256Hex() {
        XCTAssertEqual(
            AppleSignIn.hashedNonce("abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        XCTAssertEqual(
            AppleSignIn.hashedNonce(""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")
    }
}
