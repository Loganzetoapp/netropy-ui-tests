import re

from playwright.sync_api import Page, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from libraries.base_page import BasePage, port_label, port_number

# NTG 5.0 default "auto" activation: Start on an inactive testbed opens this
# confirm, then Continue runs deactivate-conflicts -> activate -> start. The
# dialog has no role="dialog", so it is found by its title text.
START_POPUP_TITLE = "Testbed is Inactive"

DIRECTIONS = ("bidirectional", "tx only", "rx only")


class TestbedEditorPage(BasePage):
    """The per-testbed config editor: 1 Ports, 2 Network Configuration,
    3 Streams, 4 Traffic and Load Profile, and the bottom bar."""

    __test__ = False  # not a pytest test class, despite the name

    def __init__(self, page: Page):
        super().__init__(page)
        self.start_button = page.get_by_role("button", name="Start", exact=True)
        self.save_button = page.get_by_role("button", name="Save", exact=True)
        # Recorded by set_direction / set_peer, applied by add_stream.
        self._directions = {}
        self._peers = {}

    # --- steps --------------------------------------------------------
    def step_header(self, number: int):
        return self.page.get_by_role("button", name=re.compile(rf"^{number} ")).first

    def open_step(self, number: int, only: bool = False) -> None:
        """Expand step `number` (headers toggle, so click only when
        collapsed). `only` also collapses the other steps, as Next does,
        so page-wide lookups see just this step."""
        header = self.step_header(number)
        if header.get_attribute("aria-expanded") != "true":
            header.click()
        expect(header).to_have_attribute("aria-expanded", "true")
        if only:
            for other in self.STEP_TITLES:
                if other != number:
                    h = self.step_header(other)
                    if h.get_attribute("aria-expanded") == "true":
                        h.click()
                        expect(h).to_have_attribute("aria-expanded", "false")

    STEP_TITLES = {1: "Ports", 2: "Network Configuration", 3: "Streams", 4: "Traffic and Load Profile"}

    def step_tab(self, number: int):
        """The stepper tab for step `number` in the "Editor steps" tablist.
        Its name is "<mark> <Title> <status>", where the mark is the step
        number, "✓" (complete) or "✗" (invalid), e.g. "✗ Streams 0 streams",
        so match on the title."""
        title = re.escape(self.STEP_TITLES[number])
        return self.page.get_by_role("tablist", name="Editor steps").get_by_role(
            "tab", name=re.compile(rf"^\S+\s+{title}\b")
        )

    # --- 1 Ports ------------------------------------------------------
    # 5.0.14 rebuilt step 1: a row per port named "Add Port N on this unit"
    # (off) / "Remove Port N on this unit" (on), each port in use gets a
    # letter (A, B, ...), and direction and peer moved to the streams.
    def port_row(self, port):
        return self.page.get_by_role(
            "row", name=re.compile(rf"^(Add|Remove) {re.escape(port_label(port))} on this unit\b")
        )

    def set_port_enabled(self, port, enabled: bool = True) -> None:
        use = self.port_row(port).get_by_role("checkbox")
        if use.is_checked() != enabled:
            # The checkbox is visually replaced by a toggle track; click its wrapper.
            use.locator("xpath=..").click()
        expect(use).to_be_checked(checked=enabled)

    def port_letter(self, port) -> str:
        """The letter the editor gave an enabled port ("A", "B", ...)."""
        button = self.port_row(port).get_by_role("button", name=re.compile(r"^Port \S+: change the label"))
        return re.match(r"^Port (\S+):", button.get_attribute("aria-label")).group(1)

    def bandwidth_field(self, port):
        """An enabled port's Bandwidth value (read-only until unlocked)."""
        return self.port_row(port).get_by_role("textbox", name=re.compile(r"^Bandwidth for port"))

    def bandwidth_unit(self, port):
        return self.port_row(port).get_by_role("combobox", name="Unit")

    def link_speed_switch(self, port):
        """On: bandwidth uses the whole link; click to unlock Bandwidth."""
        return self.port_row(port).get_by_role("switch", name=re.compile(r"^Link speed"))

    def set_line_rate(self, port, rate, unit: str = "Gbps") -> None:
        """The port's Bandwidth (what it sends, at most its link speed).
        Units are Gbps / Mbps / bps; Kbps is converted to bps."""
        if unit == "Kbps":
            rate, unit = float(rate) * 1000, "bps"
        rate = f"{float(rate):g}"
        field = self.bandwidth_field(port)
        # Read-only while the Link speed switch says "bandwidth uses all of it".
        if not field.is_editable():
            self.link_speed_switch(port).click()
            expect(field).to_be_editable()
        self.bandwidth_unit(port).select_option(unit)
        field.fill(rate)
        field.press("Tab")
        expect(field).to_have_value(rate)

    def set_direction(self, port, direction: str) -> None:
        """bidirectional / tx only / rx only (tx_only and rx_only accepted).
        5.0.14 has no per-port direction: it belongs to each stream. This
        records it, and streams added afterwards (add_stream) run one way
        from the "tx only" port to the "rx only" one."""
        label = direction.replace("_", " ")
        assert label in DIRECTIONS, f"direction {direction!r} not one of {DIRECTIONS}"
        self._directions[port_number(port)] = label

    def set_peer(self, port, peer) -> None:
        """Which port `port` sends to. Like direction, recorded for the
        streams added afterwards (5.0.14 has no per-port peer)."""
        if peer:
            self._peers[port_number(port)] = port_number(peer)
        else:
            self._peers.pop(port_number(port), None)

    def enable_ports(self, ports, rate=None, unit: str = "Gbps") -> None:
        """Turn on each port and optionally set every one's line rate."""
        self.open_step(1)
        for port in ports:
            self.set_port_enabled(port, True)
            if rate is not None:
                self.set_line_rate(port, rate, unit)

    def enabled_ports(self) -> list:
        """Port numbers on in step 1, in port order."""
        self.open_step(1)
        rows = self.page.get_by_role("row", name=re.compile(r"^Remove Port \d+ on this unit\b"))
        return [int(re.search(r"Port (\d+)", n).group(1))
                for n in rows.evaluate_all("rs => rs.map(r => r.innerText)")]

    def network_profile_select(self):
        return self.page.get_by_role("combobox", name="Network profile")

    def save_network_profile(self, name: str) -> None:
        """Step 1's "Save as": the current ports and hosts as profile `name`
        (16 chars at most; the field cuts longer names)."""
        assert len(name) <= 16, f"Profile name {name!r} is over the field's 16 chars"
        self.open_step(1)
        self.page.get_by_role("button", name="Save as", exact=True).click()
        dialog = self.page.get_by_role("dialog", name="Save as a new network profile")
        field = dialog.get_by_role("textbox", name="Name")
        field.fill(name)
        expect(field).to_have_value(name)
        dialog.get_by_role("button", name="Save profile").click()
        expect(dialog).to_be_hidden()
        expect(self.network_profile_select().locator("option", has_text=name)).to_have_count(1)

    def select_network_profile(self, name: str) -> None:
        self.open_step(1)
        self.network_profile_select().select_option(label=name)
        expect(self.network_profile_select().locator("option:checked")).to_have_text(name)

    # --- 2 Network Configuration ----------------------------------------
    # 5.0.14: one row per host (A1, B1, ...); a port's first host row is
    # named after the port. Destinations are per stream, not per port.
    def set_network_view(self, view: str) -> None:
        """5.0.14 has only the host table: "Table" is accepted, "Cards" fails."""
        assert view == "Table", f"Step 2 has no {view!r} view since 5.0.14 (host table only)"
        self.open_step(2)

    def network_row(self, port):
        """The first host row of `port` in step 2."""
        return self.page.get_by_role(
            "row", name=re.compile(rf"^Port \S+: change the label or its colour {re.escape(port_label(port))} ")
        )

    def host_details(self, port):
        """Expand the "More" panel of `port`'s first host and return it
        (Address with Hosts / IP step, MAC, Routing, Tagging)."""
        self.open_step(2)
        row = self.network_row(port)
        more = row.get_by_role("button", name=re.compile(r"^More settings for"))
        if more.get_attribute("aria-expanded") != "true":
            more.click()
        expect(more).to_have_attribute("aria-expanded", "true")
        # The panel is the next row in the host's own rowgroup.
        return row.locator("xpath=..").get_by_role("row", name=re.compile(r"^Address "))

    def set_port_address(self, port, ip: str, cidr, gateway_ip: str = None) -> None:
        """The port's first host: IP + /cidr (16-32), and optionally its
        gateway IP (the next hop for traffic off its subnet)."""
        self.open_step(2)
        row = self.network_row(port)
        src = row.get_by_role("textbox", name="IP address")
        src.fill(ip)
        src.press("Tab")
        expect(src).to_have_value(ip)
        prefix = row.get_by_role("combobox", name="Prefix")
        prefix.select_option(str(cidr).lstrip("/"))  # values are "29", labels "/29"
        expect(prefix).to_have_value(str(cidr).lstrip("/"))
        if gateway_ip:
            gw = row.get_by_role("textbox", name=re.compile(r"^Gateway IP"))
            gw.click()
            gw.fill(gateway_ip)
            gw.press("Tab")
            expect(gw).to_have_value(gateway_ip)

    def set_addressing(self, ports, ips, cidr) -> None:
        """Each port's first host gets its IP on a /cidr. Streams between
        them address each other's host, so nothing else to set."""
        for port, ip in zip(ports, ips):
            self.set_port_address(port, ip, cidr)

    # --- 3 Streams ----------------------------------------------------
    def stream_rows(self):
        return self.page.get_by_role("row", name=re.compile(r"^Select stream \d+ "))

    def stream_name(self, index: int):
        """The name field of the `index`-th stream row (0-based)."""
        return self.stream_rows().nth(index).get_by_role("textbox", name=re.compile(r"^Name of stream"))

    def stream_frame_size(self, index: int):
        return self.stream_rows().nth(index).get_by_role("textbox", name="Frame size in bytes")

    def stream_button(self, index: int, action: str):
        """A stream row's "Duplicate" / "Remove" / "Protocol" / "Source" /
        "Destination" / "Direction" button."""
        return self.stream_rows().nth(index).get_by_role("button", name=re.compile(rf"^{action}\b"))

    def stream_route(self, ports=None):
        """(source port, destination port, both ways) for new streams, from
        the directions and peers recorded by set_direction / set_peer.
        Default: the first two enabled ports, both ways."""
        ports = sorted(ports or self.enabled_ports())
        senders = [p for p in ports if self._directions.get(p) != "rx only"]
        assert senders, f"No port may send: every port in {ports} is rx only"
        src = next((p for p in senders if self._directions.get(p) == "tx only"), senders[0])
        dst = self._peers.get(src) or next(p for p in ports if p != src)
        both_ways = all(self._directions.get(p, "bidirectional") == "bidirectional" for p in (src, dst))
        return src, dst, both_ways

    def add_stream(self, protocol: str, quantity: int = 1, name: str = None,
                   source=None, destination=None, both_ways: bool = None) -> None:
        """Add `quantity` streams of `protocol` (its name in the Add streams
        catalog: "UDP", "TCP", "ICMP", "DNS", "NTP", "ARP", "VXLAN", ...)
        from `source`'s first host to `destination`'s. Unset, the route is
        stream_route(). `name` names one stream; several get "name-1",
        "name-2", ... (the app's own default is "udp-1", "udp-2", ...)."""
        if source is None or destination is None or both_ways is None:
            src, dst, both = self.stream_route()
            source = src if source is None else source
            destination = dst if destination is None else destination
            both_ways = both if both_ways is None else both_ways
        self.open_step(3)
        rows = self.stream_rows()
        before = rows.count()
        self.page.get_by_role("button", name="Add stream", exact=True).click()
        dialog = self.page.get_by_role("dialog", name="Add streams")
        self._select_host(dialog.get_by_role("combobox", name="Source"), source)
        self._select_host(dialog.get_by_role("combobox", name="Destination"), destination)
        toggle = dialog.get_by_role("button", name=re.compile(r"^Direction for new streams"))
        wanted = "both ways" if both_ways else "one way"
        if not toggle.get_attribute("aria-label").endswith(wanted):
            toggle.click()
        expect(toggle).to_have_attribute("aria-label", f"Direction for new streams: {wanted}")
        # The catalog groups collapse; the search shows the protocol wherever it is.
        dialog.get_by_role("textbox", name="Find a protocol").fill(protocol)
        add = dialog.get_by_role("button", name=f"Add a {protocol} stream", exact=True)
        for _ in range(quantity):
            add.click()
        names = dialog.get_by_role("textbox", name="Stream name")
        expect(names).to_have_count(quantity)
        if name:
            for i in range(quantity):
                names.nth(i).fill(name if quantity == 1 else f"{name}-{i + 1}")
        dialog.get_by_role("button", name=re.compile(r"^Create \d+ streams?$")).click()
        expect(dialog).to_be_hidden()
        expect(rows).to_have_count(before + quantity)

    @staticmethod
    def _select_host(select, port) -> None:
        """Pick `port`'s first host in an Add streams Source/Destination
        <select> (one optgroup per port, "Port A · Port 3")."""
        option = select.locator(f'optgroup[label$="· {port_label(port)}"] option').first
        value = option.get_attribute("value")
        select.select_option(value)
        expect(select).to_have_value(value)

    def set_all_frame_sizes(self, size: int) -> None:
        """Every stream's frame size (5.0.14 has no "apply to all")."""
        for i in range(self.stream_rows().count()):
            self.set_stream_frame_size(i, size)

    def set_stream_frame_size(self, index: int, size: int) -> None:
        """Frame size of the `index`-th stream row (0-based, in add order)."""
        self.open_step(3)
        field = self.stream_frame_size(index)
        field.fill(str(size))
        field.press("Tab")
        expect(field).to_have_value(str(size))

    # --- 4 Traffic and Load Profile -------------------------------------
    # 5.0.14: "Run length" picks Until stopped / Fixed time / Ramp. Run for
    # = ramp up + hold + ramp down, and a ramp's seconds come out of Hold.
    def open_load_profile(self) -> None:
        self.open_step(4)
        expect(self.run_length_options()).to_be_visible(timeout=10_000)

    def run_length_options(self):
        return self.page.get_by_role("radiogroup", name="How long traffic runs")

    def run_length(self, option: str):
        """The "Until stopped" / "Fixed time" / "Ramp" radio."""
        return self.run_length_options().get_by_role("radio", name=re.compile(rf"^{option}\b"))

    def stream_share(self, stream: str, port_letter: str = "A"):
        """Traffic Load: stream `stream`'s share of a port. Empty while on
        Auto, when the placeholder shows the computed share."""
        self.open_load_profile()
        return self.page.get_by_role("textbox", name=f"{stream}: share of port {port_letter}", exact=True)

    def show_load_as(self, unit: str) -> None:
        """Traffic Load's "Show load as" toggle: "%", "Gbps" or "Mbps"."""
        self.open_load_profile()
        button = self.page.get_by_role("group", name="Show load as").get_by_role("button", name=unit, exact=True)
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")

    def tx_burst(self):
        self.open_load_profile()
        return self.page.get_by_role("textbox", name=re.compile(r"^TX Burst in packets"))

    def ramp_field(self, label: str):
        """"Ramp up" / "Hold" / "Ramp down" seconds (shown with Ramp)."""
        return self.page.get_by_role("textbox", name=label, exact=True)

    def total_run_time(self):
        """The "Run for" seconds field: the whole run, ramps included."""
        return self.page.get_by_role("textbox", name="Run for", exact=True)

    def _set_seconds(self, field, secs: int) -> None:
        field.fill(str(secs))
        field.press("Tab")
        expect(field).to_have_value(str(secs))

    def _pick_run_length(self, option: str) -> None:
        self.open_load_profile()
        radio = self.run_length(option)
        if not radio.is_checked():
            radio.click()
        expect(radio).to_be_checked()

    def set_load_profile_enabled(self, enabled: bool = True) -> None:
        """Ramp on, or back to Until stopped."""
        self._pick_run_length("Ramp" if enabled else "Until stopped")

    def set_ramp(self, up: int, hold: int, down: int) -> None:
        """Ramp up, hold, ramp down (seconds): the run ends on its own after
        up + hold + down. Hold goes last: setting a ramp moves its seconds
        out of (or back into) Hold."""
        self._pick_run_length("Ramp")
        for label, secs in (("Ramp up", up), ("Ramp down", down), ("Hold", hold)):
            self._set_seconds(self.ramp_field(label), secs)
        for label, secs in (("Ramp up", up), ("Ramp down", down)):
            expect(self.ramp_field(label)).to_have_value(str(secs))
        expect(self.total_run_time()).to_have_value(str(up + hold + down))

    def set_duration(self, seconds: int) -> None:
        """Run at full rate for `seconds`, then stop (Fixed time)."""
        self._pick_run_length("Fixed time")
        self.page.get_by_role("combobox", name="Run for unit").select_option(label="sec")
        self._set_seconds(self.total_run_time(), seconds)

    # --- bottom bar ---------------------------------------------------
    def save(self) -> None:
        """Save, and wait until the Controller has accepted the change.

        Save is enabled exactly while there are unsaved changes, and a click
        sends PUT /tests/<name>; its response is the end signal. Not the
        "unsaved" badge: it clears when the PUT is *sent*, and on 5.0.10 its
        text is "UNSAVED" only through CSS, so matching that text never
        waited at all (probes 2026-10-16). Even after the 200 the Controller
        can take ~0.1 s more to return the new config from GET /tests/<name>,
        so a test reading it straight back should poll."""
        try:
            expect(self.save_button).to_be_enabled(timeout=2_000)
        except AssertionError:
            return  # nothing to save: the click would send no request
        with self.page.expect_response(_is_testbed_save, timeout=15_000) as saved:
            self.save_button.click()
        response = saved.value
        assert response.ok, f"Save refused: HTTP {response.status} {response.text()[:300]}"
        expect(self.save_button).to_be_disabled(timeout=15_000)

    def start(self, start_button=None, timeout: int = 90_000) -> None:
        """Click Start, confirm "Testbed is Inactive", and wait for traffic to
        actually run (a Stop button appears). `start_button` defaults to the
        editor bar's Start; pass a tile's Start to start from the dashboard.
        A rejected start shows only as a toast, so the failure quotes it."""
        (start_button or self.start_button).click()
        title = self.page.get_by_text(START_POPUP_TITLE, exact=True)
        # Already active + synced testbeds skip the popup and start directly.
        try:
            title.wait_for(state="visible", timeout=5_000)
        except PlaywrightTimeoutError:
            pass
        else:
            self.page.get_by_role("button", name="Continue").click()
            expect(title).to_be_hidden()
        stop = self.page.get_by_role("button", name="Stop", exact=True).first
        try:
            expect(stop).to_be_visible(timeout=timeout)
        except AssertionError as exc:
            raise AssertionError(
                f"Traffic never started after Start → Continue. On-screen toasts: {self.toasts()!r}"
            ) from exc


def _is_testbed_save(response) -> bool:
    """The editor's Save: PUT /ctrl/v1/tests/<name> (or the unit-scoped form)."""
    return response.request.method == "PUT" and bool(
        re.search(r"/ctrl/v1/(units/[^/]+/)?tests/[^/?]+$", response.url)
    )
