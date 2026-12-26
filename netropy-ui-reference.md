# Netropy 4.0 UI Reference

A control-by-control inventory of the Netropy Traffic Generator web UI, built by
clicking through the app. This exists to speed up writing role-based Playwright
selectors for new tests — it's not a test plan (see `netropy-ui-test-plan.md`
for that) and it doesn't cover *why* each area matters.

Compiled against the live box, chromium, logged in as `test`.

---

## What changed in 5.0.34 (mapped 2026-12-18 on 192.168.173.135)

The unit went from 5.0.16 to **5.0.34** without notice (Menu → About, or `GET /ctrl/v1/system`).
Mapped by opening every menu, dialog and editor control on throwaway drafts named `zz-prb-*`,
deleted afterwards. Nothing was started, activated, reserved or released, and no unit setting was
saved. Library changes that follow from this are in `libraries/` (see its README).

**Dashboard**
- Testbed rows gained a selection checkbox (`checkbox "Select <name>"`, plus "Select every
  testbed shown" in the header) and a `button "<name> details"` beside the name. Column filters
  (Feature / State / User / Created) open a `dialog "Filter by …"` with a `listbox` and Clear.
- Expanded row: `button "Edit <name>"`, the run mode, port/host/stream counts, `button "Copy UID
  <uid>"`, `tablist "Show"` (Streams / Hosts), "Continue setup", and a "Results" panel with the
  latest run. The UID is also still a `data-tip` on the row.
- **Export** on an incomplete draft asks first: "Export "<name>" … the exported JSON is the
  saved draft as it stands" with Cancel / **Export anyway** (no download until then).
- The Start button on an incomplete testbed is disabled, its tooltip says why ("Not ready — At
  least one port is required").
- **New Network Profile** opens a full page, not a dialog: Profile name, Description, a
  Topology view (Spreadsheet "coming soon") with a DUT node, "Add ports", a Network Table and
  "Connections" (paths between hosts). Breadcrumb Dashboard › Network profiles.
- Create dialog: modules Traffic Engine, Session Strike, **RFC 2544 (now available, was
  "Coming soon")**, AppPlayback / DNS Storm / DDoS Storm / Attack Library (not licensed). Name
  field `textbox "Testbed name Up to 16 characters"`, placeholder "Pick a module".
- Top bar: **Account** opens a dialog (name, email, testbed and reserved-port counts,
  Preferences: Animation, **Dashboard: New / Classic**, Color tone, Dark mode, Centered
  layout, High contrast; "Change password — Soon"). **Menu** lists Dark mode, User, Settings,
  About, Help, Sign out; it closes on a click outside, not on Escape. The theme and layout
  preferences live in the browser's localStorage (`tgen-theme`, `tgen-layout`, …).
- **Settings** is one page with sections Status, Management (management port, DHCP address),
  Ports, Users, Testbeds & Units, License, Firmware. **Help** links to the REST API docs
  (Swagger) and the OpenAPI spec.

**Statistics page**
- Its heading is now the testbed's name (h1); "Statistics" appears only in the breadcrumb
  (Dashboard › Testbeds › <name> › Statistics). Earlier builds had "Statistics — <name>".
- An inactive testbed shows "Live statistics / <name> isn't active" with **Activate & Start**
  and **Open Editor**, plus "Configure Test". A saved run is reached by `button "Last run #N
  <duration>"` ("Opens the saved report"); the runs table (RUN / STARTED / DURATION /
  BENCHMARKS / REPORT, row "#1LATEST …", PDF link) is still there.
- After a Traffic Engine run: `status "Run duration and status"` ("0:00:10 / 0:00:10 Saved run ·
  #1 100%"), Started / Ended times, "↩ Return to live", `button "Test Reports 1 Latest #1 · …"`
  over a table **Run / Started / Duration / Result / Report**. With no pass/fail rules the
  Result cell is `button "No rules"` + "Edit this run's rules" (was "pass" + ⚙); Report has PDF,
  "More formats", "Delete this run". Port Statistics (Display Values Long/Short, Latency
  Auto/ms/µs, Columns ▾; per-port Tx/Rx frames, loss %, rates, latency, jitter), Graphs
  (Throughput, Packet Rate, Frame Loss, Latency, Jitter; window, Aggregate / Per Stream, scope,
  direction) and Stream Statistics follow.

**Traffic Engine editor** (same four steps; what is new)
- Header: `button "Options"` opens `menu "Options"`: Save, Rename…, Stats, Save network as
  profile…, Start, Activate, Delete testbed. `button "Edit name and description"` opens
  `dialog "Test details"` (Name 16, Description 200). The "Traffic and Load Profile" tab now
  starts complete ("✓ … until stopped").
- Step 1: the port label button opens `dialog "Port N label"` (Letter, 10 label colours).
  Advanced adds a port-card view (Add port, Remove port A, Select ports).
- Step 2: **Tagging is None / C-Tag / S-Tag / MPLS** (was None / 802.1Q / 802.1ad / QinQ /
  MPLS). C-Tag: VLAN ID (default 100) + Priority (PCP). S-Tag: outer tag type (802.1ad or
  QinQ), outer VLAN ID (300) and PCP, plus the inner tag. The row button is "Add tagging: C-Tag".
  **IP assignment adds IPv6** (Static / DHCP / Random / IPv6; IPv6 hosts default to
  2001:db8:1::a/64, prefixes /128–/32, gateways by Neighbour Discovery). The Address button
  opens a `listbox "Address"`. Gateway "Static" needs a gateway MAC (the step turns ✗ until it
  has one); an empty MAC means ARP.
- Step 3: **Load mode** (Percent / Rate (L1) / Packet rate) above the table and in step 4.
  New default frame size **1500 B** (was 1024). Toolbar: "Edit the selected streams" (bulk) and
  "Remove the selected streams". The protocol chip opens `dialog "Edit stream N"` (packet
  profile, route, name, frame size, load; "Save as protocol profile"). Source / Destination open
  a `listbox` of hosts; Destination also offers **External** (an address reached through the
  sender's gateway; receive-only). The Direction button now cycles with the label "Source sends
  to destination. Swap source and destination". Advanced adds `dialog "View and columns"`
  (Streams / Paths view, Compact / Standard / Full, column toggles).
- Add streams catalogue: **IPv6** group (UDP (IPv6), TCP (IPv6), ICMPv6), Application gained
  **SSH, Telnet, FTP, IMAP, POP3**, plus **VoIP** (SIP, RTP, RTCP, MGCP, MEGACO/H.248),
  **Layer 2** (ARP, Raw Ethernet) and **Tunnel** (VXLAN, MPLS). "Custom stack" builds a stream
  layer by layer (starts as Raw Ethernet, "Add layer", frame layout bar, "Add N streams").
- Step 4: Run Length, Traffic Load and Connectivity Checks are cards collapsed behind "<card>:
  show the settings". Connectivity Checks offers Ping (to each stream's destination, each
  host's gateway, or an address), Traceroute, ARP and DHCP, each with its own Run button.
- Stored config gains `load-profile` and `evaluation` (pass/fail rules).

**Session Strike editor**
- **Several streams per testbed** (was one): each stream is a collapsible card ("Collapse
  stream <PROTOCOL> … <name> …"), "Add Stream" stays enabled.
- **No Advanced switch**: every field is always shown.
- Step 1: **V-Hosts moved to the port** (`spinbutton "Port N virtual hosts"`, 1–255). Prefixes
  are **/1 to /30** (were /25–/32; /31 and /32 are gone); a new port defaults to 10.0.0.2/24.
  The step mentions ports "on this unit or a peer".
- Step 2 fields: **Concurrent → Connections**; HTTP/HTTPS gained **Requests per connection**,
  **HTTP Version** (HTTP/1.1) and **Headers** (add, presets, paste, up to 16); "Max req" is now
  **Max requests** (HTTP, HTTPS, QUIC), **Max transfers** (FTP) or **Max messages** (SMTP);
  SMTP "Hostname" is **Server hostname**; FTP's default path is /upload.dat. **Keep-alive and
  the TLS switch are gone.** File size defaults to **1 GB** (was 1024 B), and changing the size
  unit converts the number shown (1500 GB → 1500000000000 B) rather than reinterpreting it.
  Protocol radios read "HTTP HTTP/1.1 · TCP · port 80", "HTTPS HTTP/1.1 · TCP, TLS · port 443".
- Step 3 adds **Test Evaluation**: a run passes when every rule that is on holds. Rules pick
  Connection errors (%) or Average connections/s (conn/s), Client or Server side, at most / at
  least, and a limit. New testbeds have rule 1 (Connection errors, client, at most 1 %) **off**.
  Rules can be saved and loaded as a "Test profile". Stored as `evaluation.rule[]` (`metric`
  `conn-errors` / `avg-cps`, `scope`, `op`, `value`, `unit`, `enabled`).

**RFC 2544 editor** (new module)
- Steps: 1 Ports (exactly two; the DUT sits between them), 2 Network Configuration (per-port
  L2/L3), 3 Benchmarks, 4 Summary. Steps 2–4 stay locked until two ports are on.
- Benchmarks: East/West port and UDP port (10000 / 20000), Test direction (unidirectional by
  default), **Throughput** (frame sizes 64–1518 B plus a custom size, trial duration 60 s, max
  trials 16, search resolution 1 %), **Latency**, **Frame Loss Rate**. Stored under `rfc2544`.

**Accessibility notes** (reported in netropy-ui-findings.md): Session Strike stream cards have no
role or name (tests fall back to the `.ss-uni-row` class); the RFC 2544 Throughput / Latency /
Frame Loss Rate enable checkboxes have no accessible name; the testbed row's Export / Clone /
Delete icons are still unnamed buttons.

## What changed in 5.0.9 (mapped 2026-10-11 on 192.168.173.212)

The firmware version is on **Menu → Settings** ("Version 5.0.9") and in `GET /ctrl/v1/system`
(`version`). The suite records it per run. Compared with 5.0.7:

- **Testbed details row (table view).** The first column is **Expand** (`button "Expand details"`,
  tooltip "Configuration summary + latest run"). Expanded, it shows:
  - **Configuration**: feature, port count, stream count, run duration ("until stopped" /
    ramp total), and per port its line-rate share, Src IP/CIDR, Dst IP, VLAN, role ("Bidirectional ·
    paired ↔ Port 4") and max rate. A stream table follows: Stream / Protocol / Frame / Share / Ports
    / Settings ("L4 2048 → 2048 · TTL 64").
  - **Latest run**: "Run #N · PASS", date, duration and end reason ("· stopped"), `Open run #N`,
    Stats and "All reports (N)" buttons. Then cumulative avg rate, total loss, avg latency
    (min · max), total frames (rx). A per-port table follows: TX frames / RX frames / Avg TX rate /
    Avg RX rate / Loss / Latency / Jitter. Last comes "Run history · last N".
  - These are the same numbers as the saved run in `GET /tests/{name}/runs/{id}`, which the
    summary sheet reads.
- **Ownership on cards and rows.** "User / Created by / Created / In use by". For a testbed you
  don't own, **Start** and **Delete** are disabled with "Owned by admin. Only its owner or an admin
  can change it." Clone is "Clone (without ports)". Reports is a numbered button ("View saved runs
  on the Stats page").
- **Port Status** rows include MAC / PCI / SFP / MTU in the Port cell. For ports held by another
  user's testbed, the Reserve cell reads "Release — In use by testbed "TE" — releasing deactivates
  it". The API reports `releasable: false` for those ports (see UI issues below).
- **Editor**: a stepper of `tab`s at the top (`"1 Ports 2 Ports"`, `"3 Streams 1 stream"`,
  `"4 Traffic and Load Profile until stopped"`), plus **Show all steps** (on: every step
  rendered) and **Collapse all steps**. Step headers are still `button "N <Title> …"`. Steps 2–4
  read "select ports first" until a port is on. Column headers carry tooltips.
- **Network step**: the CIDR select offers **/25–/32 only** (values `"25"`…`"32"`, labels
  `"/25"`…). `/24` and wider don't exist. The column header is just "/".
- **Load Profile**: the toggle is an **unlabelled `checkbox`** next to "Load profile". Off, it reads
  **"Disabled | Runs until Manual Stop"** plus a "Manual Stop — no end time" chip (a status chip, not
  a picker). On ("Ramp enabled"), Ramp up / Hold time / Ramp down are unchanged, with unit selects
  now labelled `"Ramp up unit"` etc. A Total Duration badge and the formula line are shown.
  "Testbed-wide bandwidth cap is not configurable yet."
- **Stats page**: the header reads "LIVE · IDLE". Buttons: `▶ Start`, a "Test Reports N saved"
  toggle. Report buttons per run are **⚙ PDF XLSX CSV JSON FULL ZIP** (FULL is new) and "Delete
  run". The idle panel is `status` "Ready to start traffic", with `Last run #N · … ` and
  `Start Traffic`.
- **Settings page** (Menu → Settings; it's an in-app view, so leave via `← Dashboard`, since
  `goto("/")` stays on Settings). Filter chips: All / Management / Ports / Users /
  **API Tokens & Units** / Testbed / System. API Tokens can mint a token. Units lets you add peer
  units (multisite). Testbed has port Reserve/Reset/**Reset all** and **Download backup**. System has
  License (TrafficEngine + SessionStrike licensed) and firmware upload (admin only).
- **Menu** (gear, `button "Menu"`): Dark mode / User / Settings / About / Help / Sign out.
- **Add Stream modal** (a `.modal-overlay` div): the Name-prefix textbox and the **Quantity
  spinbutton have no labels**; each is the only one of its role inside the overlay. New protocols:
  OSPFv2, RIPv2, SSH, Telnet, FTP, IMAP, POP3, BGP, RTCP (WIP), MGCP, MEGACO/H.248, Raw Ethernet,
  MPLS (plus the existing UDP/TCP/ICMP, IPv6 trio, HTTP/HTTPS WIP, DNS, NTP, SIP/RTP WIP, ARP, VXLAN).

**UI issues seen (report, don't test)**:
1. Logged in as `test`, on admin's "TE" testbed, the Stats page shows `▶ Start`, `Start Traffic`
   and `Delete run` enabled. The dashboard disables Start for the same testbed.
2. The Port Status `Release` button is enabled on admin's ports 3/4 while `/units/local/ports`
   says `releasable: false`.
3. The Load Profile checkbox and the Network "/" CIDR select have no accessible name.

---

## What changed in NTG 5.0 (5.0.7, mapped 2026-09-30 on 192.168.173.89)

The rest of this file describes 4.0. Differences that matter for tests:

- **Start replaces Activate.** Tiles and table rows show **Start / Stats /
  Edit**. Start on an inactive testbed opens a confirm popup titled
  **"Testbed is Inactive"** ("Start will activate *name* on the unit,
  then run traffic…") with **Cancel / Continue** and a "Don't show this
  again" checkbox (`localStorage['tgen-autoactivate-seen']`). Continue
  deactivates any of your own idle testbeds holding the same ports,
  activates, starts traffic, then jumps to Stats. Use
  `TestbedEditorPage.start()` (or `DashboardPage.start_from_tile()`) instead of clicking through this by hand.
- **Activation Mode preference** (User menu → Preferences):
  `localStorage['tgen-activate-mode']` = `auto` (default, above) or
  `manual`, which brings back the 4.0 **Apply → Start** split.
- **Editor bottom bar:** Discard Changes / Delete / Save / **Start**
  (no Apply in auto mode). Start's gating is what Apply's was (needs
  ports + ≥1 stream).
- **Testbeds section defaults to Table view** (`tgen-tb-view`). The
  `page` fixture pins `cards` so `.tb-tile` helpers keep working. The
  list also loads after Port Status, so wait for "N saved · M active"
  (the `dashboard` fixture does) before counting tiles.
- **Network Configuration step defaults to Table view** — click the
  `tab "▦ Cards"` to get `.ne-pcard` cards.
- **Port Status** shows `Unreserved` (4.0: `Available`) and a per-port
  Reset button; the wizard's Ports step shows `available` /
  `⚠ reserved by you`. Ports 3 & 4 auto-peer when both are enabled.
- **Removed:** the Load Profile **Iterations** field.
- **Export JSON** now includes the testbed `uid`.
- Licenses: SessionStrike is licensed on this unit; RFC 2544 is not.
- Confirm dialogs (delete, start popup, clone) are plain divs with no
  `role="dialog"`, `aria-modal` or focus trap; card icon buttons
  (export/clone/delete) still have no accessible name.

---

## Top bar

Present on every screen.

- **Account button** (avatar + name/"User", top right area) — opens a **modal**
  (not a dropdown), with:
  - Testbeds count / Ports reserved count (two stat tiles)
  - **Account**: "Change password" (currently shows a `SOON` badge — disabled),
    "Back up testbeds" (downloads a file — chevron `>` suggests a sub-view)
  - **Customization**: Dark mode toggle, "Hide dashboard system & status" toggle
  - **Accessibility**: High contrast toggle
  - Modal has a fixed height with no internal scroll; closes via the `×` button
    top-right.
- **Menu button** (gear icon, far top-right) — opens a **dropdown** (distinct
  from the Account modal above), with: Dark mode, About, Help, Settings,
  **Sign out**. This is where logout actually lives, not the Account modal.
  - Caveat: in the accessibility tree these menu items render as unlabeled
    `<button>` elements (icon + text) — `get_by_role("button", name=...)`
    still resolves them by visible text fine in Playwright, this is just a
    quirk of some lightweight inspection tools.
- Header also shows: system status dot ("online"), current UTC clock (never
  assert on this — see CLAUDE.md), and on the dashboard specifically, "←
  Dashboard" / testbed name breadcrumbs when inside a testbed or Statistics
  view.

## Dashboard — Port Status table

Columns: PORT, LINK, SPEED, MAC ADDRESS, STATUS, RESERVED BY, TEST NAME,
RESERVE, RESET.

- **Reserve/Release button** — toggles per row. Reserving fires
  `POST /ctrl/v1/units/local/ports/{n}/reserve`, flips STATUS to `Reserved`
  (red/orange text), RESERVED BY to `<username> (you)`, shows a toast ("Port N
  reserved."), and the button becomes "Release" with tooltip "Release the
  reservation". Releasing is the mirror (toast "Port N released.").
- **Per-port Reset button** (circular arrow icon) — exists but its effect
  against shared hardware is unconfirmed; not exercised here.
- **"Reset All"** button (top right of the section) — exists but never
  automate this; effect on shared hardware unconfirmed.
- Table rows are addressable via `get_by_role("row", name="Port N")` — the
  accessible name is a concatenation of the whole row's cell text, so
  substring matching on "Port N" works and is already used elsewhere in this
  repo (`test_smoke.py`, `test_t3_port_management.py`).

## Network Profiles section

- Empty state: "No network profiles yet — **+ Create one.**"
- **Import** button, **Export all** button (downloads), **+ Create Network
  Profile** button — not exercised (network profile creation is T9, out of
  scope for this pass).

## Testbeds section

Header shows "N saved · N active" and a **grid/list view toggle** (two small
icon buttons). Both views expose the same actions, just laid out differently:

- **Grid (card) view**: each card has — testbed icon, name, module type
  ("Traffic Engine"), a small download icon, a duplicate/copy icon, a red
  trash (delete) icon, `UID: <short-uid>` with its own copy-to-clipboard icon,
  "Linerate: X · Streams: N", a "Reports: N" button, and **Activate** /
  **Edit** buttons at the bottom.
- **List (table) view**: columns NAME, FEATURE, STATE, UID, LINERATE,
  STREAMS, REPORTS, ACTIONS (Activate, Edit, download, duplicate, delete).
- **Activate is disabled** (greyed out) when the testbed has no configured
  line rate (e.g. a draft with no ports enabled yet) — observed on `TE-01`
  which has `Linerate: —`. Don't assume Activate is always clickable; check
  STATE/LINERATE first.
- **+ Create Testbed** button opens a modal: testbed name field, a module
  picker grid (Traffic Engine is the only unlocked tile in this license;
  RFC 2544, Session Strike, AppPlayback, RFC 9411, DDoS Storm, DNS Storm,
  VoIP/SIP, OTT Video, ThreatStorm, PQC are all shown with a lock icon and are
  unclickable — matches the license gating noted in the plan's T4 section),
  Cancel / **Create draft** buttons. Creating a draft immediately shows a
  toast ("Saved draft \"<name>\" (inactive).") and adds a card/row with STATE
  `INACTIVE`.
- **Delete** shows a confirmation modal: "Delete testbed — Remove
  **\<name\>** from the unit? The configuration is not recoverable." with
  Cancel / Delete buttons. Confirms via toast ("Deleted \"<name>\".").
- **Reports button** on a card navigates to `Statistics — <name>` (see below),
  not a download by itself.

## The 4-step wizard (Edit → per-testbed configuration page)

Not a modal — it's a single scrollable page with an accordion/stepper, one
section expanded at a time. Header shows testbed name, UID (with copy icon),
module type, STATE badge, and an `UNSAVED` badge once anything changes. A
"← Dashboard" button returns to the main screen. Bottom bar (always visible):
**Discard Changes**, **Delete**, **Save**, **Apply** (Apply activates the
testbed — stays disabled until the config is valid, e.g. at least 1 stream
and ports configured).

### Step 1 — Ports
- **Roster / Topology** view toggle (top right), plus a chevron to
  collapse/expand the whole step.
- Roster (table) view columns: USE (toggle), PORT, MAX RATE, STATUS,
  MULTISITE (checkbox), DIRECTION (`bidirectional` / `tx only` / `rx only`),
  PEER PORT (`— none —` plus every *other* port — confirms peer options
  exclude self), LINE RATE (number input + unit select `Gbps`/`Mbps`/`Kbps`).
- Toggling USE on for a port makes that row's other controls interactive
  (they're disabled/greyed while USE is off) and adds a "Save as a new
  profile…" button next to the Network profile dropdown.
- **Validation example observed**: enabling exactly one port and trying to
  proceed shows a tooltip: *"a single-port testbed must be multisite — or add
  a second port to continue"* — blocks progress until you either check
  Multisite or enable a second port.
- Topology view: draws each enabled port as a card (IP, MAX rate badge, a
  Peer dropdown, TX&RX/TX/RX segmented buttons, line rate + unit, an × to
  remove) with arrows into a "DUT" node on the right. Has its own **+ Add
  Port** / **Select Ports…** buttons and a **Next →** button.

### Step 2 — Network Configuration
- **Cards / Table** view toggle, plus its own Network profile dropdown +
  "Save as a new profile…".
- Per enabled port, a card with:
  - **Source IP**: IP assignment (`Custom`/`Random`), IP/CIDR/Mask fields
    (CIDR select offers `/25`–`/32`), a live "N HOSTS" circle badge, IP Inc
    field, and inline hint text like `10.0.0.2 (1 host)`.
  - **Source MAC**: MAC assignment (`Custom`/`Random`/`Per-stream`), Base MAC,
    MAC Inc.
  - **Destination**: DST IP field with a chain-link **auto-fill button**
    ("Auto-fill from N src-ip") that pulls the peer port's source IP; a
    Gateway/Dest MAC segmented toggle (tabs) for "Next hop", each with its own
    auto-fill-from-peer button ("Auto-fill from N src-mac").
  - **Tagging**: Encap select — `None` / `VLAN` / `QinQ`.
- With 2 ports enabled and peered, Port 1's Dest IP auto-populated to Port 2's
  Source IP and vice versa — the auto-link behavior appears to fire
  automatically once ports are peered, not just on manual button click.

### Step 3 — Streams
- Empty state: "No streams yet — the testbed can be saved as a draft, but
  applying requires at least one." + **+ Add Stream** button.
- **Add Stream modal**: a protocol list on the left (grouped: IPv4 —
  UDP/TCP/ICMP; IPv6 — UDP(IPv6)/TCP(IPv6)/ICMPv6; Application —
  HTTP/HTTPS/DNS/NTP, HTTP and HTTPS tagged `WIP`; VoIP — SIP/RTP, both
  tagged `WIP`), a search-protocols box, a Name-prefix field ("prefix when
  adding several"), a Quantity field, and a detail panel on the right (title,
  description, LAYER STACK chips, default ports, a "WILL CREATE" preview of
  the resulting stream name(s)). Cancel / **Add stream**.
- Once added, streams render as a table: NAME (editable), INTERFACE PORT ID
  (dropdown: `All ports` + each individual port), LAYERS (chips: e.g.
  Ethernet/IPv4/UDP/Payload — plan notes these open a sub-editor, not yet
  mapped here), STATE (`enabled`/toggle), FRAME SIZE (number input), plus
  duplicate and delete icons per row.
- Section-level controls above the table: **FRAME SIZE — APPLY TO ALL** (input
  + "Apply to all" button) and **DISTRIBUTE ACROSS PORTS** (`All Ports` /
  `Alternate` / `Sequence` buttons).

### Step 4 — Traffic and Load Profile
- **Traffic Profile** (left): a per-port selector dropdown, a unit toggle
  (`%` / `Gbps` / `Mbps` / `bps`), a donut chart (center shows stream count),
  a legend list of streams with their % share and an inline pencil edit icon
  per stream, a USED/REMAINING readout, and an **Edit all** button.
- **Load Profile** (right): starts as a single toggle — "Disabled — traffic
  runs at full rate". Enabling it ("Ramp enabled") reveals:
  - An **Iterations** field and a **Total Duration** badge (e.g. "1m 20s").
  - A ramp graph (0 → 100% → 100% → 0, i.e. trapezoid) with draggable-looking
    points labeled ramp up / hold / ramp down.
  - **Ramp up / Hold time / Ramp down** number fields, each with a `sec` unit
    dropdown, plus a live formula line: "Total run time = ramp-up + hold +
    ramp-down = 10 + 60 + 10 = 80s".
- **Burst & Rate — applies to all ports** (below Traffic Profile): **TX burst
  (packets)** field (placeholder "1 — blank = datapath default", with hint
  text about small frames needing a larger batch to reach line rate) and
  **Bandwidth cap (Gbps)** field (placeholder "line rate" = blank means
  uncapped).
- A collapsed **"Connectivity diagnostics"** sub-section, tagged `WORK IN
  PROGRESS` — matches the plan's T13 deferred note; don't build tests against
  it yet.

## Statistics / Reports view

Reached via a testbed card's "Reports: N" button, or presumably after
Activate. URL pattern not recorded; navigated via in-app button only.

Header: "Statistics — \<name\>" with UID, module type, STATE badge, "←
Dashboard" and "✎ Edit" buttons.

**Test Reports** panel (collapsible via a "hide" link):
- Columns: RUN (e.g. `#6`, latest tagged `LATEST`), STARTED AT, DURATION
  (with an end-reason chip like `MANUAL STOP`), TOTAL TEST TIME, AVG TX, AVG
  RX, LOSS %, RESULT (`PASS`/presumably `FAIL`, plus a small circular info
  icon), REPORT (five export-format buttons per row: **PDF XLSX CSV JSON
  ZIP** — all downloads, not exercised here), DELETE (trash icon per row).
- Pagination: Rows-per-page `5`/`10`/`25`/`All`, "Showing 1–5 of N", page
  arrows.
- Below the table, when the testbed isn't currently active: an empty-state
  panel — "Testbed not active — Activate this testbed from its configuration
  page to collect statistics." This is presumably where live metric
  tabs/charts (Throughput, Packet Rate, Latency, Frame Loss, Jitter — per the
  plan's T11) render instead, once a run is live; not confirmed in this pass
  since Activate was never clicked.
- Every observed report row showed `0.000 %` loss regardless of duration —
  consistent with the existing open question about the real PASS/FAIL loss
  threshold/rounding (see `netropy-ui-test-plan.md`).

## Not covered in this pass

- Anything behind **Activate** (live Statistics charts, KPI cards, run
  completion flow) — deliberately not triggered; real traffic generation is
  out of scope for a documentation-only pass.
- Any download (Export all, per-testbed export icon, Back up testbeds, PDF/
  XLSX/CSV/JSON/ZIP report exports) — buttons noted by label only, not
  clicked.
- Per-port Reset and dashboard Reset All — noted by label only, per the
  standing safety rule against automating them.
- Network Profile creation flow, and Import/Export round-trip for both
  testbeds and profiles.
- The Streams step's per-layer editors (clicking a layer chip like
  "Ethernet"/"UDP" — mentioned in the plan as not yet mapped).
