import SwiftUI

struct HealthImportView: View {
    @StateObject private var model: HealthImportViewModel
    let onBack: () -> Void

    init(model: HealthImportViewModel = HealthImportViewModel(), onBack: @escaping () -> Void) {
        _model = StateObject(wrappedValue: model)
        self.onBack = onBack
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text("Import selected Apple Health readings into your Bordercore account. Your data is sent to the Bordercore server only when you tap Sync now.")
                    Button(model.hasLoaded ? "Refresh sources and saved choices" : "Connect Apple Health") {
                        Task { await model.connect() }
                    }
                    .disabled(model.isBusy)
                } footer: {
                    Text("Bordercore requests read access only. Choose which health categories Apple allows it to read in the permission sheet.")
                }

                if model.hasLoaded {
                    ForEach(HealthTracker.allCases) { tracker in
                        let groups = model.groups.filter { $0.tracker == tracker }
                        Section {
                            if groups.isEmpty {
                                Text("No readable sources found.")
                                    .foregroundStyle(.secondary)
                            } else {
                                Toggle("Import \(tracker.title.lowercased())", isOn: Binding(
                                    get: { groups.contains { model.selected.contains($0.selection) } },
                                    set: { model.setTracker(tracker, selected: $0) }
                                ))
                                ForEach(groups) { group in
                                    Toggle(group.title, isOn: Binding(
                                        get: { model.selected.contains(group.selection) },
                                        set: { enabled in
                                            if enabled { model.selected.insert(group.selection) }
                                            else { model.selected.remove(group.selection) }
                                        }
                                    ))
                                }
                            }
                        } header: {
                            Text(tracker.title)
                        }
                        .disabled(model.isBusy)
                    }

                    Section {
                        Toggle("Recheck all available history", isOn: $model.importAllHistory)
                            .disabled(model.isBusy)
                        Button("Sync now") { Task { await model.sync() } }
                            .disabled(model.isBusy || model.selected.isEmpty)
                    } footer: {
                        Text("Normally only new readings are checked. Recheck history after changing Health permissions or deleting imported records in Bordercore. Existing readings are skipped. This import does not delete records when they are removed from Apple Health.")
                    }
                }

                Section("Import status") {
                    HealthImportStatusCard(progress: model.importProgress, isBusy: model.isBusy,
                        status: model.status, error: model.errorMessage)
                }
                if model.hasLoaded {
                    Section {
                        Text("An empty category can mean there is no data or read access was not granted. You can change access in Apple Health settings, then refresh sources. Keep Bordercore open during an import.")
                            .foregroundStyle(.secondary)
                    }
                }
            }
            .navigationTitle("Apple Health")
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Back", action: onBack).disabled(model.isBusy)
                }
            }
        }
    }
}

struct HealthImportStatusCard: View {
    let progress: HealthImportProgress?
    let isBusy: Bool
    let status: String
    let error: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(alignment: .center, spacing: 10) {
                if isBusy {
                    ProgressView().controlSize(.small)
                } else if progress?.phase == .complete {
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
                } else if error != nil {
                    Image(systemName: "exclamationmark.circle.fill").foregroundStyle(.orange)
                }
                Text(progress?.title ?? status)
                    .font(.headline)
                    .fixedSize(horizontal: false, vertical: true)
            }

            if let progress {
                if !progress.source.isEmpty && (progress.phase == .importing || progress.phase == .stopped) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Source").font(.caption).foregroundStyle(.secondary)
                        Text(progress.source).fixedSize(horizontal: false, vertical: true)
                    }
                }

                Divider()
                HStack(alignment: .top, spacing: 16) {
                    count(progress.imported, label: "Added")
                    count(progress.skipped, label: "Already imported")
                }

                if progress.phase == .complete {
                    Text("Your source choices are saved.")
                        .font(.footnote).foregroundStyle(.secondary)
                } else if progress.phase == .savingChoices {
                    Text("All selected sources checked. Saving choices for next time…")
                        .font(.footnote).foregroundStyle(.secondary)
                } else if progress.sourceNumber > 0 {
                    Text("Source \(progress.sourceNumber) of \(progress.sourceCount)")
                        .font(.footnote).monospacedDigit().foregroundStyle(.secondary)
                }

                if progress.phase == .stopped {
                    Text("Readings already added are safe. Retry to continue; your saved source choices are unchanged.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }

            if let error {
                Text(error).font(.footnote).foregroundStyle(.red)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.vertical, 4)
    }

    private func count(_ value: Int, label: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(value, format: .number)
                .font(.title2.weight(.semibold))
                .monospacedDigit()
                .minimumScaleFactor(0.75)
                .lineLimit(1)
            Text(label).font(.caption).foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}
