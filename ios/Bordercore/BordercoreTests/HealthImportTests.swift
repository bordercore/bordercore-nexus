import XCTest
import HealthKit
import SwiftUI
@testable import Bordercore

@MainActor
final class HealthImportTests: XCTestCase {
    private let scale = HealthSelection(kind: "weight", source: "Apple Health · Scale")
    private let watch = HealthSelection(kind: "steps", source: "Apple Health · Watch")

    func testRestoresServerChoicesAndLeavesNewSourcesUnchecked() async {
        let health = MockHealthImport()
        health.groups = [group(scale), group(watch)]
        let api = MockHealthImportAPI()
        api.remembered = [scale]
        let model = HealthImportViewModel(health: health, api: api, tokenProvider: { "account-a" })
        await model.connect()
        XCTAssertTrue(model.hasLoaded)
        XCTAssertEqual(model.selected, [scale])
        XCTAssertTrue(api.payloads.isEmpty)
    }

    func testOnlySelectedSourcesAreReadAndChoicesSavedAfterUpload() async {
        let health = MockHealthImport()
        health.groups = [group(scale), group(watch)]
        let api = MockHealthImportAPI()
        api.remembered = [scale]
        let model = HealthImportViewModel(health: health, api: api, tokenProvider: { "account-a" })
        await model.connect()
        await model.sync()
        XCTAssertEqual(health.readGroups, [scale])
        XCTAssertEqual(api.payloads.count, 2)
        XCTAssertFalse(api.payloads[0].complete)
        XCTAssertTrue(api.payloads[1].complete)
        XCTAssertEqual(Set(api.payloads[1].available), [scale, watch])
        XCTAssertEqual(api.payloads[1].selection, [scale])
        XCTAssertEqual(health.savedAnchors, 1)
        XCTAssertTrue(model.status.contains("Import complete"))
        XCTAssertEqual(model.importProgress?.phase, .complete)
        XCTAssertEqual(model.importProgress?.imported, 1)
        XCTAssertEqual(model.importProgress?.skipped, 0)
        XCTAssertEqual(model.importProgress?.sourceNumber, 1)
        XCTAssertEqual(model.importProgress?.sourceCount, 1)
    }

    func testFailedUploadDoesNotAdvanceAnchorOrRememberChoices() async {
        let health = MockHealthImport()
        health.groups = [group(scale)]
        let api = MockHealthImportAPI()
        api.remembered = [scale]
        api.failUpload = true
        let model = HealthImportViewModel(health: health, api: api, tokenProvider: { "account-a" })
        await model.connect()
        await model.sync()
        XCTAssertEqual(health.savedAnchors, 0)
        XCTAssertEqual(api.payloads.count, 1)
        XCTAssertFalse(api.payloads[0].complete)
        XCTAssertNotNil(model.errorMessage)
        XCTAssertEqual(model.importProgress?.phase, .stopped)
        XCTAssertEqual(model.importProgress?.imported, 0)
        api.failUpload = false
        await model.sync()
        XCTAssertEqual(health.savedAnchors, 1)
        XCTAssertTrue(api.payloads.last!.complete)
    }

    func testNoNewReadingsStillRemembersSelections() async {
        let health = MockHealthImport()
        health.groups = [group(scale)]
        health.records = []
        let api = MockHealthImportAPI()
        api.remembered = [scale]
        let model = HealthImportViewModel(health: health, api: api, tokenProvider: { "account-a" })
        await model.connect()
        await model.sync()
        XCTAssertEqual(api.payloads.count, 1)
        XCTAssertTrue(api.payloads[0].complete)
    }

    func testAccountChangeCannotUploadPreviouslyLoadedHealthData() async {
        let health = MockHealthImport()
        health.groups = [group(scale)]
        let api = MockHealthImportAPI()
        api.remembered = [scale]
        var token = "account-a"
        let model = HealthImportViewModel(health: health, api: api, tokenProvider: { token })
        await model.connect()
        token = "account-b"
        await model.sync()
        XCTAssertTrue(api.payloads.isEmpty)
        XCTAssertTrue(health.readGroups.isEmpty)
        XCTAssertNotNil(model.errorMessage)
    }

    func testRecheckHistoryDoesNotUseSavedAnchor() async {
        let health = MockHealthImport()
        health.groups = [group(scale)]
        let api = MockHealthImportAPI()
        api.remembered = [scale]
        let model = HealthImportViewModel(health: health, api: api, tokenProvider: { "account-a" })
        await model.connect()
        model.importAllHistory = true
        await model.sync()
        XCTAssertEqual(health.loadedAnchors, 0)
    }

    func testSleepAndQuantityConversionMatchExportPrecision() throws {
        let start = Date(timeIntervalSince1970: 1736500000.75)
        let end = start.addingTimeInterval(300)
        let sample = HKQuantitySample(type: HKQuantityType(.stepCount), quantity: HKQuantity(unit: .count(), doubleValue: 42),
            start: start, end: end)
        let record = try XCTUnwrap(HealthImportService.records(for: sample).first)
        XCTAssertEqual(record["value"], "42")
        XCTAssertEqual(record["unit"], "count")
        XCTAssertEqual(record["startDate"], "2025-01-10T09:06:40Z")
        let sleep = HKCategorySample(type: HKCategoryType(.sleepAnalysis), value: HKCategoryValueSleepAnalysis.asleepREM.rawValue,
            start: start, end: end)
        XCTAssertEqual(try HealthImportService.records(for: sleep).first?["value"], "HKCategoryValueSleepAnalysisAsleepREM")
    }

    func testBloodPressureUploadsBothHalvesWithOneInterval() throws {
        let start = Date(timeIntervalSince1970: 1736500000)
        let systolic = HKQuantitySample(type: HKQuantityType(.bloodPressureSystolic),
            quantity: HKQuantity(unit: .millimeterOfMercury(), doubleValue: 120), start: start, end: start)
        let diastolic = HKQuantitySample(type: HKQuantityType(.bloodPressureDiastolic),
            quantity: HKQuantity(unit: .millimeterOfMercury(), doubleValue: 80), start: start, end: start)
        let pair = HKCorrelation(type: HKCorrelationType(.bloodPressure), start: start, end: start, objects: [systolic, diastolic])
        let records = try HealthImportService.records(for: pair)
        XCTAssertEqual(records.count, 2)
        XCTAssertEqual(records.map { $0["value"] }, ["120", "80"])
        XCTAssertEqual(records[0]["startDate"], records[1]["startDate"])
    }

    func testSourceNamesMatchServerNormalization() {
        XCTAssertEqual(HealthSelection.sourceName("  Scale  "), "Apple Health · Scale")
        XCTAssertEqual(HealthSelection.sourceName(""), "Apple Health · Unknown source")
        let longName = HealthSelection.sourceName(String(repeating: "a", count: 110))
        XCTAssertEqual(longName.unicodeScalars.count, 100)
        XCTAssertEqual(longName, "Apple Health · aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa · c9ffb5b08152cb8")
    }

    func testSelectionScreenInLightAndDarkModes() async throws {
        let health = MockHealthImport()
        health.groups = [group(scale), group(watch)]
        let api = MockHealthImportAPI()
        api.remembered = [scale]
        let model = HealthImportViewModel(health: health, api: api, tokenProvider: { "preview-account" })
        await model.connect()
        for style in [UIUserInterfaceStyle.light, .dark] {
            let controller = UIHostingController(rootView: HealthImportView(model: model, onBack: {}))
            let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first)
            let window = UIWindow(windowScene: scene)
            window.frame = CGRect(x: 0, y: 0, width: 390, height: 844)
            window.overrideUserInterfaceStyle = style
            window.rootViewController = controller
            window.makeKeyAndVisible()
            controller.view.layoutIfNeeded()
            try await Task.sleep(for: .milliseconds(250))
            var rendered = false
            let image = UIGraphicsImageRenderer(bounds: window.bounds).image { _ in
                rendered = window.drawHierarchy(in: window.bounds, afterScreenUpdates: true)
            }
            XCTAssertTrue(rendered)
            let attachment = XCTAttachment(image: image)
            attachment.name = "Health selection \(style == .light ? "light" : "dark")"
            attachment.lifetime = .keepAlways
            add(attachment)
            XCTAssertEqual(model.selected, [scale])
            window.isHidden = true
        }
    }

    private func group(_ selection: HealthSelection) -> HealthSourceGroup {
        HealthSourceGroup(tracker: HealthTracker(rawValue: selection.kind)!, sources: [], selection: selection)
    }
}

@MainActor
private final class MockHealthImport: HealthImportProviding {
    var groups: [HealthSourceGroup] = []
    var readGroups: [HealthSelection] = []
    var records = [["type": "test-record"]]
    var savedAnchors = 0
    var loadedAnchors = 0
    func authorize() async throws {}
    func discoverSources() async throws -> [HealthSourceGroup] { groups }
    func readPage(group: HealthSourceGroup, anchor: HKQueryAnchor?) async throws -> HealthImportService.Page {
        readGroups.append(group.selection)
        return HealthImportService.Page(records: records, anchor: HKQueryAnchor(fromValue: 1), hasMore: false)
    }
    func anchorKey(group: HealthSourceGroup, token: String) -> String { token + group.id }
    func savedAnchor(key: String) -> HKQueryAnchor? {
        loadedAnchors += 1
        return nil
    }
    func saveAnchor(_ anchor: HKQueryAnchor, key: String) throws { savedAnchors += 1 }
}

@MainActor
private final class MockHealthImportAPI: HealthImportAPIProviding {
    var remembered: [HealthSelection] = []
    var payloads: [HealthUpload] = []
    var failUpload = false
    func preferences(token: String) async throws -> HealthImportPreferences {
        HealthImportPreferences(selection: remembered)
    }
    func upload(_ payload: HealthUpload, token: String) async throws -> HealthImportResult {
        payloads.append(payload)
        if failUpload { throw APIError.invalidResponse }
        return HealthImportResult(imported: payload.records.count, skipped: 0)
    }
}
