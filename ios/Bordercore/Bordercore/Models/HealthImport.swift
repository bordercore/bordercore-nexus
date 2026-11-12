import Foundation
import HealthKit
import CryptoKit

struct HealthSelection: Codable, Hashable, Identifiable {
    let kind: String
    let source: String
    var id: String { kind + "|" + source }

    static func sourceName(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let name = "Apple Health · " + (trimmed.isEmpty ? "Unknown source" : trimmed)
        // Match Python's Unicode code-point count and JSON fingerprint exactly.
        guard name.unicodeScalars.count > 100 else { return name }
        let encoded = pythonJSONString(name)
        let hash = SHA256.hash(data: Data(encoded.utf8)).map { String(format: "%02x", $0) }.joined()
        return String(String.UnicodeScalarView(name.unicodeScalars.prefix(82))) + " · " + hash.prefix(15)
    }

    private static func pythonJSONString(_ value: String) -> String {
        var output = "\""
        for unit in value.utf16 {
            switch unit {
            case 34: output += "\\\""
            case 92: output += "\\\\"
            case 8: output += "\\b"
            case 9: output += "\\t"
            case 10: output += "\\n"
            case 12: output += "\\f"
            case 13: output += "\\r"
            case 32...126: output += String(UnicodeScalar(unit)!)
            default: output += String(format: "\\u%04x", unit)
            }
        }
        return output + "\""
    }
}

enum HealthTracker: String, CaseIterable, Identifiable {
    case weight, bloodPressure = "blood-pressure", restingHeartRate = "resting-heart-rate", hrv, sleep, steps
    var id: String { rawValue }
    var title: String {
        switch self {
        case .weight: return "Weight"
        case .bloodPressure: return "Blood pressure"
        case .restingHeartRate: return "Resting heart rate"
        case .hrv: return "Heart rate variability"
        case .sleep: return "Sleep"
        case .steps: return "Steps"
        }
    }
    var sampleType: HKSampleType {
        switch self {
        case .weight: return HKQuantityType(.bodyMass)
        case .bloodPressure: return HKCorrelationType(.bloodPressure)
        case .restingHeartRate: return HKQuantityType(.restingHeartRate)
        case .hrv: return HKQuantityType(.heartRateVariabilitySDNN)
        case .sleep: return HKCategoryType(.sleepAnalysis)
        case .steps: return HKQuantityType(.stepCount)
        }
    }
    var readTypes: Set<HKObjectType> {
        if self == .bloodPressure {
            // Correlation access is granted through its constituent quantities.
            return [HKQuantityType(.bloodPressureSystolic), HKQuantityType(.bloodPressureDiastolic)]
        }
        return [sampleType]
    }
}

struct HealthSourceGroup: Identifiable {
    let tracker: HealthTracker
    let sources: Set<HKSource>
    let selection: HealthSelection
    var id: String { selection.id }
    var title: String { String(selection.source.dropFirst("Apple Health · ".count)) }
}

struct HealthImportPreferences: Decodable {
    let selection: [HealthSelection]
}

struct HealthUpload: Encodable {
    let session_id: String
    let selection: [HealthSelection]
    let available: [HealthSelection]
    let records: [[String: String]]
    let complete: Bool
}

struct HealthImportResult: Decodable {
    let imported: Int
    let skipped: Int
}

enum HealthImportError: LocalizedError {
    case unavailable, authorization, unsupportedSample, missingAnchor
    var errorDescription: String? {
        switch self {
        case .unavailable: return "Apple Health is not available on this device."
        case .authorization: return "Apple Health access could not be requested. Try again in Health settings."
        case .unsupportedSample: return "A health reading could not be converted. No further readings were imported."
        case .missingAnchor: return "Apple Health did not return import progress. Please try again."
        }
    }
}
