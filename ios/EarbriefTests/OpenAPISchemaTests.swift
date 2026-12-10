import XCTest
@testable import Earbrief

/// docs/api/openapi.json is copied into the test bundle. Every route the client calls must exist in
/// it with that method, and every route in it must have a client method, so a renamed server route
/// fails here.
final class OpenAPISchemaTests: XCTestCase {
    func paths() throws -> [String: [String: Any]] {
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "openapi", withExtension: "json"))
        let json = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any]
        return try XCTUnwrap(json?["paths"] as? [String: [String: Any]])
    }

    func testEveryClientRouteIsInTheSchema() throws {
        let paths = try paths()
        for route in Route.allCases {
            let item = try XCTUnwrap(paths[route.template], "\(route.method) \(route.template)")
            XCTAssertNotNil(item[route.method.lowercased()], "\(route.method) \(route.template)")
        }
    }

    func testEverySchemaRouteHasAClientRoute() throws {
        let known = Set(Route.allCases.map { "\($0.method) \($0.template)" })
        for (path, methods) in try paths() {
            for method in methods.keys where ["get", "post", "put", "patch", "delete"].contains(method) {
                XCTAssertTrue(known.contains("\(method.uppercased()) \(path)"), "\(method) \(path)")
            }
        }
    }
}
