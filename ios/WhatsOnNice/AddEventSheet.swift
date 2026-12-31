import SwiftUI

/// "Add an event", natively. Same fields, checks and review queue as the site
/// form (templates/index.html.jinja, #sform): nothing goes live until it is
/// approved. Kept short: the email is asked once and remembered on the phone.
struct AddEventSheet: View {
    @Environment(EventStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @AppStorage("add.email") private var savedEmail = ""

    @State private var title = ""
    @State private var day = Date()
    @State private var time = Day.calendar.date(bySettingHour: 20, minute: 0, second: 0, of: Date()) ?? Date()
    @State private var severalDays = false
    @State private var endDay = Date()
    @State private var town = "Nice"
    @State private var venue = ""
    @State private var category = "concert"
    @State private var note = ""
    @State private var link = ""
    @State private var email = ""

    @State private var problem: String?
    @State private var duplicate: Event?
    @State private var duplicateOK = false
    @State private var sending = false
    @State private var sent = false
    @State private var asking = false

    /// Something typed that would be lost.
    private var started: Bool {
        !sent && [title, venue, note, link].contains { !trimmed($0).isEmpty }
    }

    /// The scraper's categories, as the site form offers them.
    private let categories: [(String, String)] = [
        ("concert", "Concerts"), ("expo", "Exhibitions"), ("scene", "Stage & theatre"),
        ("danse", "Tango & dance"), ("visite", "Guided visits"), ("atelier", "Workshops"),
        ("brocante", "Brocantes & vide-greniers"), ("marche", "Markets & fêtes"),
        ("social", "Social & expat"), ("business", "Business, tech & AI"),
        ("sport", "Sport"), ("autre", "Clubs & other"),
    ]

    var body: some View {
        NavigationStack {
            if sent { thanks } else { form }
        }
        // A swipe down can't throw away a half-written event; Cancel asks.
        .interactiveDismissDisabled(started)
        .onAppear {
            if email.isEmpty { email = savedEmail }
            // Opened from an empty feed: start where she already was. Read once
            // and cleared, so opening it later from More does not inherit a
            // stale Menton.
            if let t = store.addTown { town = t; store.addTown = nil }
            if let d = store.addDay { day = d; endDay = d; store.addDay = nil }
        }
    }

    // MARK: the form

    private var form: some View {
        Form {
            // Problems show at the top, where the eye is after tapping Send.
            if let problem {
                Section { Text(problem).foregroundStyle(.red) }
            }
            if let d = duplicate, !duplicateOK {
                Section {
                    Text("This looks like it's already listed: **\(d.title)** · \(Day.line(for: d))\(d.venue.map { " · \($0)" } ?? "").")
                    Button("It's a different event, add it anyway") { duplicateOK = true; Task { await send() } }
                }
            }
            Section {
                TextField("Event name", text: $title)
                    .font(Theme.font(17, .bold))
            } footer: { Text("The event's own name, not the venue.") }

            Section("When") {
                DatePicker("Date", selection: $day, in: Calendar.current.startOfDay(for: Date())..., displayedComponents: .date)
                DatePicker("Starts at", selection: $time, displayedComponents: .hourAndMinute)
                Toggle("Runs over several days", isOn: $severalDays.animation())
                if severalDays {
                    DatePicker("Last day", selection: $endDay, in: day..., displayedComponents: .date)
                }
            }
            .environment(\.timeZone, Day.zone)

            Section("Where") {
                NavigationLink {
                    TownChooser(selection: $town)
                } label: {
                    LabeledContent("Town", value: town)
                }
                TextField("Venue", text: $venue)
            }

            Section {
                Picker("Category", selection: $category) {
                    ForEach(categories, id: \.0) { Text($0.1).tag($0.0) }
                }
                TextField("Note: price, what to expect… (optional)", text: $note, axis: .vertical)
                TextField("Link (optional)", text: $link)
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }

            Section {
                TextField("Your email", text: $email)
                    .keyboardType(.emailAddress)
                    .textContentType(.emailAddress)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            } footer: {
                Text("Just to confirm it's really you. Never shown on the site, and remembered on this phone for next time.")
            }

        }
        .scrollDismissesKeyboard(.interactively)
        .navigationTitle("Add an event")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button("Cancel") { if started { asking = true } else { dismiss() } }
                    .confirmationDialog("Discard this event?", isPresented: $asking, titleVisibility: .visible) {
                        Button("Discard event", role: .destructive) { dismiss() }
                        Button("Keep editing", role: .cancel) {}
                    }
            }
            ToolbarItem(placement: .confirmationAction) {
                if sending { ProgressView() } else {
                    Button("Send") { Task { await send() } }.bold()
                }
            }
        }
        .onChange(of: day) { _, d in if endDay < d { endDay = d } }
    }

    private var thanks: some View {
        VStack(spacing: 18) {
            Image(systemName: "checkmark.circle.fill").font(.system(size: 54)).foregroundStyle(Theme.accent)
            Text("Thank you!").font(.custom("HelveticaNeue-Bold", size: 28, relativeTo: .title))
            Text("It's queued for review. Once it's approved it appears on the site and in the app, usually within a day.")
                .multilineTextAlignment(.center)
                .foregroundStyle(Theme.softInk)
            Button("Done") { dismiss() }.buttonStyle(BoxButtonStyle(filled: true)).padding(.top, 8)
        }
        .padding(32)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.paper)
    }

    // MARK: checks + sending (mirrors the site form)

    private func trimmed(_ s: String) -> String { s.trimmingCharacters(in: .whitespacesAndNewlines) }

    private func send() async {
        problem = nil
        let t = trimmed(title), v = trimmed(venue), e = trimmed(email), l = trimmed(link)
        guard t.count >= 3 else { problem = "Please add the event's name."; return }
        guard !v.isEmpty else { problem = "Please add a venue."; return }
        guard e.range(of: #"^[^@\s]+@[^@\s]+\.[^@\s]+$"#, options: .regularExpression) != nil else {
            problem = "That email address doesn't look right."; return
        }
        if !l.isEmpty {
            guard let u = URL(string: l), ["http", "https"].contains(u.scheme?.lowercased() ?? "") else {
                problem = "Paste a full web address starting with https://."; return
            }
        }
        let start = Day.string(day)
        guard start >= Day.today else { problem = "That date is in the past. Pick an upcoming date."; return }
        let end = severalDays ? Day.string(endDay) : nil
        let hm = Day.calendar.dateComponents([.hour, .minute], from: time)
        let timeText = String(format: "%02d:%02d", hm.hour ?? 0, hm.minute ?? 0)

        // Already listed? Warn once; the person knows their event better than
        // a fuzzy match does, so they can still send it.
        if !duplicateOK, let d = findDuplicate(title: t, start: start, town: town) {
            duplicate = d
            return
        }

        sending = true
        defer { sending = false }
        func json(_ v: String?) -> Any { v ?? NSNull() }
        let body: [String: Any] = [
            "title": t, "start_date": start, "end_date": json(end), "time": timeText,
            "town": town, "venue": v, "category": category,
            "url": json(l.isEmpty ? nil : l), "note": json(trimmed(note).isEmpty ? nil : trimmed(note)), "email": e,
        ]
        var req = URLRequest(url: SubmitConfig.endpoint)
        req.httpMethod = "POST"
        req.setValue(SubmitConfig.publishableKey, forHTTPHeaderField: "apikey")
        req.setValue("Bearer \(SubmitConfig.publishableKey)", forHTTPHeaderField: "Authorization")
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("return=minimal", forHTTPHeaderField: "Prefer")
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        do {
            let (data, resp) = try await URLSession.shared.data(for: req)
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            if (200..<300).contains(code) {
                savedEmail = e
                withAnimation { sent = true }
            } else {
                problem = friendly(String(data: data, encoding: .utf8) ?? "", code)
            }
        } catch {
            problem = "No connection. Check your internet and try again."
        }
    }

    /// The site's friendlySubmitError: database constraint names → plain words.
    private func friendly(_ text: String, _ status: Int) -> String {
        let t = text.lowercased()
        if t.contains("start_sane") { return "Please pick an upcoming date." }
        if t.contains("end_after_start") { return "The last day can't be before the first." }
        if t.contains("title_len") { return "The event name needs to be 3 to 200 characters." }
        if t.contains("town_len") { return "That town name doesn't look right." }
        if t.contains("url_is_http") || t.contains("regular expression") { return "That link doesn't look right. Paste a full web address starting with https://." }
        if t.contains("category") { return "Please choose a category." }
        if t.contains("email") { return "That email address doesn't look right." }
        if status == 409 || t.contains("duplicate") { return "That event looks like it's already listed." }
        return "Sorry, that didn't go through. Please check the fields and try again."
    }

    private func norm(_ s: String) -> String {
        s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: .init(identifier: "fr_FR"))
            .replacingOccurrences(of: "[^a-z0-9]+", with: " ", options: .regularExpression)
            .trimmingCharacters(in: .whitespaces)
    }

    /// Same fuzzy match as the site: same day (within a run), same town, and
    /// one title inside the other or 60% of words shared.
    private func findDuplicate(title: String, start: String, town: String) -> Event? {
        let a = norm(title)
        return store.events.first { e in
            guard start >= e.start, start <= e.lastDay, norm(e.town) == norm(town) else { return false }
            let b = norm(e.title)
            if a.contains(b) || b.contains(a) { return true }
            let A = Set(a.split(separator: " ")), B = Set(b.split(separator: " "))
            let inter = A.intersection(B).count
            return Double(inter) / Double(max(1, A.union(B).count)) >= 0.6
        }
    }
}

/// Towns as already spelled on the site, searchable, busiest first — so the
/// list stays clean (no "nice", "Nice06" variants), as on the web form.
struct TownChooser: View {
    @Environment(EventStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @Binding var selection: String
    @State private var query = ""

    /// Accents and capitals don't matter: "eze" finds Èze.
    static func matching(_ query: String, in towns: [String]) -> [String] {
        func plain(_ s: String) -> String { s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: nil) }
        let q = plain(query.trimmingCharacters(in: .whitespaces))
        return q.isEmpty ? towns : towns.filter { plain($0).contains(q) }
    }

    var body: some View {
        let o = store.townOptions
        let all = o.top + o.rest
        let shown = Self.matching(query, in: all)
        List(shown, id: \.self) { t in
            Button {
                selection = t
                dismiss()
            } label: {
                HStack {
                    Text(t).foregroundStyle(Theme.ink)
                    Spacer()
                    if t == selection { Image(systemName: "checkmark").foregroundStyle(Theme.accent) }
                }
            }
        }
        .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always), prompt: "Start typing a town")
        .navigationTitle("Town")
        .navigationBarTitleDisplayMode(.inline)
    }
}
