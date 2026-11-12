import Foundation
import HealthKit

@MainActor
protocol HealthImportProviding {
    func authorize() async throws
    func discoverSources() async throws -> [HealthSourceGroup]
    func readPage(group: HealthSourceGroup, anchor: HKQueryAnchor?) async throws -> HealthImportService.Page
    func anchorKey(group: HealthSourceGroup, token: String) -> String
    func savedAnchor(key: String) -> HKQueryAnchor?
    func saveAnchor(_ anchor: HKQueryAnchor, key: String) throws
}

extension HealthImportService: HealthImportProviding {}

struct HealthImportProgress {
    enum Phase { case importing, savingChoices, complete, stopped }
    var phase: Phase = .importing
    var tracker = ""
    var source = ""
    var sourceNumber = 0
    var sourceCount: Int
    var imported = 0
    var skipped = 0

    var title: String {
        switch phase {
        case .importing: return tracker.isEmpty ? "Preparing import" : "Importing \(tracker)"
        case .savingChoices: return "Saving your choices"
        case .complete: return "Import complete"
        case .stopped: return "Import stopped"
        }
    }
}

@MainActor
protocol HealthImportAPIProviding {
    func preferences(token: String) async throws -> HealthImportPreferences
    func upload(_ payload: HealthUpload, token: String) async throws -> HealthImportResult
}

struct HealthImportAPI: HealthImportAPIProviding {
    func preferences(token: String) async throws -> HealthImportPreferences {
        try await APIClient.shared.get(HealthImportService.endpoint, token: token)
    }
    func upload(_ payload: HealthUpload, token: String) async throws -> HealthImportResult {
        try await APIClient.shared.post(HealthImportService.endpoint, token: token, body: payload)
    }
}

@MainActor
final class HealthImportViewModel: ObservableObject {
    @Published private(set) var groups: [HealthSourceGroup] = []
    @Published var selected: Set<HealthSelection> = []
    @Published private(set) var isBusy = false
    @Published private(set) var hasLoaded = false
    @Published private(set) var status = "Connect to choose the trackers and sources to import."
    @Published private(set) var errorMessage: String?
    @Published private(set) var importProgress: HealthImportProgress?
    @Published var importAllHistory = false

    private let health: any HealthImportProviding
    private let api: any HealthImportAPIProviding
    private let tokenProvider: () -> String?
    private var loadedToken: String?

    init(health: any HealthImportProviding = HealthImportService(),
         api: any HealthImportAPIProviding = HealthImportAPI(),
         tokenProvider: @escaping () -> String? = { AuthManager.shared.getToken() }) {
        self.health = health
        self.api = api
        self.tokenProvider = tokenProvider
    }

    func connect() async {
        guard !isBusy else { return }
        isBusy = true
        errorMessage = nil
        importProgress = nil
        defer { isBusy = false }
        do {
            guard let token = tokenProvider() else { throw APIError.unauthorized }
            status = "Loading your saved choices…"
            let preferences = try await api.preferences(token: token)
            try await health.authorize()
            status = "Finding available sources…"
            let discovered = try await health.discoverSources()
            guard tokenProvider() == token else { throw APIError.unauthorized }
            groups = discovered
            selected = Set(preferences.selection).intersection(Set(discovered.map(\.selection)))
            loadedToken = token
            hasLoaded = true
            status = "Your last successful import choices are restored. New sources start unchecked."
        } catch {
            errorMessage = error.localizedDescription
            status = "Could not load Apple Health. You can try again."
        }
    }

    func sync() async {
        guard !isBusy, hasLoaded, !selected.isEmpty else { return }
        isBusy = true
        errorMessage = nil
        defer { isBusy = false }
        let chosen = groups.filter { selected.contains($0.selection) }
        let available = groups.map(\.selection)
        let selection = chosen.map(\.selection)
        let sessionID = UUID().uuidString
        importProgress = HealthImportProgress(sourceCount: chosen.count)
        do {
            guard let token = tokenProvider(), loadedToken == token else { throw APIError.unauthorized }
            for (index, group) in chosen.enumerated() {
                importProgress?.tracker = group.tracker.title
                importProgress?.source = group.title
                importProgress?.sourceNumber = index + 1
                let key = health.anchorKey(group: group, token: token)
                var anchor = importAllHistory ? nil : health.savedAnchor(key: key)
                while true {
                    try Task.checkCancellation()
                    guard tokenProvider() == token else { throw APIError.unauthorized }
                    let page = try await health.readPage(group: group, anchor: anchor)
                    guard tokenProvider() == token else { throw APIError.unauthorized }
                    if !page.records.isEmpty {
                        let result = try await api.upload(HealthUpload(session_id: sessionID, selection: selection,
                            available: available, records: page.records, complete: false), token: token)
                        importProgress?.imported += result.imported
                        importProgress?.skipped += result.skipped
                    }
                    // Advance only after the server acknowledged this page.
                    // Retrying a failed upload is safe, including after app exit.
                    try health.saveAnchor(page.anchor, key: key)
                    anchor = page.anchor
                    if !page.hasMore { break }
                }
            }
            guard tokenProvider() == token else { throw APIError.unauthorized }
            importProgress?.phase = .savingChoices
            _ = try await api.upload(HealthUpload(session_id: sessionID, selection: selection,
                available: available, records: [], complete: true), token: token)
            importAllHistory = false
            importProgress?.phase = .complete
            status = "Import complete"
        } catch {
            errorMessage = error.localizedDescription
            importProgress?.phase = .stopped
            status = "Import stopped"
        }
    }

    func setTracker(_ tracker: HealthTracker, selected enabled: Bool) {
        let pairs = Set(groups.filter { $0.tracker == tracker }.map(\.selection))
        if enabled { selected.formUnion(pairs) }
        else { selected.subtract(pairs) }
    }
}
