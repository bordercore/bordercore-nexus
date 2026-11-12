import Foundation
import HealthKit
import CryptoKit

/// Read-only HealthKit access. Nothing in this service writes to Apple Health.
@MainActor
final class HealthImportService {
    private let store = HKHealthStore()
    private let defaults: UserDefaults
    static let endpoint = "/quantified-self/apple-health/device/"

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    func authorize() async throws {
        guard HKHealthStore.isHealthDataAvailable() else { throw HealthImportError.unavailable }
        let readTypes = HealthTracker.allCases.reduce(into: Set<HKObjectType>()) { $0.formUnion($1.readTypes) }
        try await store.requestAuthorization(toShare: [], read: readTypes)
    }

    func discoverSources() async throws -> [HealthSourceGroup] {
        var groups: [HealthSourceGroup] = []
        for tracker in HealthTracker.allCases {
            let sources: Set<HKSource> = try await withCheckedThrowingContinuation { continuation in
                let query = HKSourceQuery(sampleType: tracker.sampleType, samplePredicate: nil) { _, sources, error in
                    if let error { continuation.resume(throwing: error) }
                    else { continuation.resume(returning: sources ?? []) }
                }
                store.execute(query)
            }
            // The ZIP importer identifies sources by display name. Combine apps
            // sharing that name here, while retaining all their HealthKit IDs.
            let byName = Dictionary(grouping: sources, by: { HealthSelection.sourceName($0.name) })
            for name in byName.keys.sorted() {
                groups.append(HealthSourceGroup(tracker: tracker, sources: Set(byName[name]!),
                    selection: HealthSelection(kind: tracker.rawValue, source: name)))
            }
        }
        return groups
    }

    struct Page {
        let records: [[String: String]]
        let anchor: HKQueryAnchor
        let hasMore: Bool
    }

    func readPage(group: HealthSourceGroup, anchor: HKQueryAnchor?) async throws -> Page {
        // A blood-pressure correlation expands into two records; stay below
        // the backend's 500-record request limit for every tracker.
        let limit = 200
        return try await withCheckedThrowingContinuation { continuation in
            let query = HKAnchoredObjectQuery(type: group.tracker.sampleType,
                predicate: HKQuery.predicateForObjects(from: group.sources), anchor: anchor, limit: limit) {
                _, samples, deleted, nextAnchor, error in
                if let error { continuation.resume(throwing: error); return }
                guard let nextAnchor else { continuation.resume(throwing: HealthImportError.missingAnchor); return }
                do {
                    let records = try (samples ?? []).flatMap { try Self.records(for: $0) }
                    continuation.resume(returning: Page(records: records, anchor: nextAnchor,
                        hasMore: (samples?.count ?? 0) + (deleted?.count ?? 0) >= limit))
                } catch { continuation.resume(throwing: error) }
            }
            store.execute(query)
        }
    }

    func anchorKey(group: HealthSourceGroup, token: String) -> String {
        let server = Bundle.main.object(forInfoDictionaryKey: "API_BASE_URL") as? String ?? "default"
        let identities = group.sources.map { $0.bundleIdentifier + ":" + $0.name }.sorted()
        let scope = ([server, token, group.id] + identities).joined(separator: "\n")
        let hash = SHA256.hash(data: Data(scope.utf8)).map { String(format: "%02x", $0) }.joined()
        return "health-import-v1." + hash
    }

    func savedAnchor(key: String) -> HKQueryAnchor? {
        guard let data = defaults.data(forKey: key) else { return nil }
        return try? NSKeyedUnarchiver.unarchivedObject(ofClass: HKQueryAnchor.self, from: data)
    }

    func saveAnchor(_ anchor: HKQueryAnchor, key: String) throws {
        let data = try NSKeyedArchiver.archivedData(withRootObject: anchor, requiringSecureCoding: true)
        defaults.set(data, forKey: key)
    }

    nonisolated static func records(for sample: HKSample) throws -> [[String: String]] {
        if let correlation = sample as? HKCorrelation {
            let types: [HKQuantityTypeIdentifier] = [.bloodPressureSystolic, .bloodPressureDiastolic]
            return try types.map { type in
                let objects = correlation.objects(for: HKQuantityType(type))
                guard objects.count == 1, let quantity = objects.first as? HKQuantitySample else {
                    throw HealthImportError.unsupportedSample
                }
                // Use the correlation's interval and source for both halves.
                return record(sample: correlation, type: quantity.quantityType.identifier,
                    value: quantity.quantity.doubleValue(for: HKUnit.millimeterOfMercury()), unit: "mmHg")
            }
        }
        if let category = sample as? HKCategorySample {
            let stages: [Int: String] = [0: "InBed", 1: "AsleepUnspecified", 2: "Awake",
                3: "AsleepCore", 4: "AsleepDeep", 5: "AsleepREM"]
            guard category.categoryType == HKCategoryType(.sleepAnalysis), let stage = stages[category.value] else {
                throw HealthImportError.unsupportedSample
            }
            var result = baseRecord(sample: sample, type: category.categoryType.identifier)
            result["value"] = "HKCategoryValueSleepAnalysis" + stage
            return [result]
        }
        guard let quantity = sample as? HKQuantitySample else { throw HealthImportError.unsupportedSample }
        let unit: HKUnit
        let label: String
        switch quantity.quantityType {
        case HKQuantityType(.bodyMass): unit = .gramUnit(with: .kilo); label = "kg"
        case HKQuantityType(.restingHeartRate): unit = HKUnit.count().unitDivided(by: .minute()); label = "count/min"
        case HKQuantityType(.heartRateVariabilitySDNN): unit = .secondUnit(with: .milli); label = "ms"
        case HKQuantityType(.stepCount): unit = .count(); label = "count"
        default: throw HealthImportError.unsupportedSample
        }
        return [record(sample: sample, type: quantity.quantityType.identifier,
            value: quantity.quantity.doubleValue(for: unit), unit: label)]
    }

    nonisolated private static func record(sample: HKSample, type: String, value: Double, unit: String) -> [String: String] {
        var result = baseRecord(sample: sample, type: type)
        result["value"] = String(format: "%.15g", locale: Locale(identifier: "en_US_POSIX"), value)
        result["unit"] = unit
        return result
    }

    nonisolated private static func baseRecord(sample: HKSample, type: String) -> [String: String] {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        // Apple export.xml has whole-second timestamps. Use the same precision
        // so imports from the phone and ZIP produce identical fingerprints.
        var result = ["type": type, "sourceName": sample.sourceRevision.source.name,
            "startDate": formatter.string(from: Date(timeIntervalSince1970: floor(sample.startDate.timeIntervalSince1970))),
            "endDate": formatter.string(from: Date(timeIntervalSince1970: floor(sample.endDate.timeIntervalSince1970)))]
        if let zone = sample.metadata?[HKMetadataKeyTimeZone] as? String { result["timezone"] = zone }
        return result
    }
}
