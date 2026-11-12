import SwiftUI

struct QuantifiedSelfMainView: View {
    @State private var showingHealthImport = false
    let onBack: () -> Void

    var body: some View {
        if showingHealthImport {
            HealthImportView { showingHealthImport = false }
        } else {
            NavigationStack {
                List {
                    Section {
                        Button {
                            showingHealthImport = true
                        } label: {
                            Label("Import Apple Health", systemImage: "heart.text.clipboard")
                        }
                    } header: {
                        Text("Import data")
                    } footer: {
                        Text("Choose health trackers and sources to import into your Bordercore account.")
                    }
                }
                .navigationTitle("Quantified Self")
                .toolbar {
                    ToolbarItem(placement: .topBarLeading) {
                        Button("Back", action: onBack)
                    }
                }
            }
        }
    }
}
