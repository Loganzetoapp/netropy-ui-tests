import re
from typing import List, Optional

from playwright.sync_api import Locator, Page, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from libraries.base_page import BasePage, number_text, port_label
from libraries.testbed_spec import parse_direction

# NTG 5.0 default "auto" activation: Start on an inactive testbed opens this
# confirm, then Continue runs deactivate-conflicts -> activate -> start. The
# dialog has no role="dialog", so it is found by its title text.
START_POPUP_TITLE = "Testbed is Inactive"


class EditorBar(BasePage):
    """What every module's editor shares: the numbered steps and the bottom
    bar (Save, Start). TestbedEditorPage (Traffic Engine) and
    SessionStrikeEditorPage build on it."""

    STEP_TITLES = {}

    def __init__(self, page: Page):
        super().__init__(page)
        self.start_button = page.get_by_role("button", name="Start", exact=True)
        self.save_button = page.get_by_role("button", name="Save", exact=True)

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

    def step_tab(self, number: int):
        """The stepper tab for step `number` in the "Editor steps" tablist.
        Its name is "<mark> <Title> <status>", where the mark is the step
        number, "✓" (complete) or "✗" (invalid), e.g. "✗ Streams 0 streams",
        so match on the title."""
        title = re.escape(self.STEP_TITLES[number])
        return self.page.get_by_role("tablist", name="Editor steps").get_by_role(
            "tab", name=re.compile(rf"^\S+\s+{title}\b")
        )

    def show_all_steps(self, on: bool = True) -> None:
        """The "Show all steps" switch. On (the default): every step on one
        page, each under a header that opens and closes it. Off: only the
        step whose tab is picked, with no headers, so open_step() can't be
        used; pick a step with step_tab(n).click()."""
        switch = self.page.get_by_role("switch", name="Show all steps")
        if (switch.get_attribute("aria-checked") == "true") != on:
            switch.click()
        expect(switch).to_have_attribute("aria-checked", "true" if on else "false")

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

    def delete_testbed(self) -> None:
        """Delete the open testbed: the editor's Delete, then the confirm's;
        returns once the app has left the editor for the dashboard. Only for
        a testbed this test created."""
        # The editor has to be up: on the dashboard, "Delete" would match a
        # Network Profiles row, and that profile may be a colleague's.
        steps = self.page.get_by_role("tablist", name="Editor steps")
        expect(steps).to_be_visible()
        delete = self.page.get_by_role("button", name="Delete", exact=True)
        expect(delete).to_be_visible(timeout=10_000)
        delete.click()
        # With the confirm open, two buttons are named "Delete": the editor's,
        # dimmed behind the overlay, and the dialog's. Only its class tells
        # the dialog's apart.
        self.page.locator("button.btn-danger", has_text="Delete").click()
        expect(steps).to_be_hidden(timeout=10_000)

    def start(self, start_button=None, timeout: int = 90_000, attempts: int = 1) -> None:
        """Click Start, confirm "Testbed is Inactive", and wait for traffic to
        actually run (a Stop button appears). `start_button` defaults to the
        editor bar's Start; pass a tile's Start to start from the dashboard.
        A rejected start shows only as a toast, so the failure quotes it.
        `attempts` > 1 retries a start the unit rejects with an "Activating
        ... failed" toast (seen as "ntg_portd RELEASE_PORTS: Invalid
        argument" a few times in a row before a start succeeds)."""
        start_button = start_button or self.start_button
        rejections = []
        for attempt in range(1, attempts + 1):
            if attempt > 1:
                # Clear the last attempt's toast so it isn't read as this one's.
                self.dismiss_toasts()
                expect(self._rejected_toast()).to_be_hidden()
                expect(start_button).to_be_enabled()
            try:
                rejection = self._click_start(start_button, timeout)
            except AssertionError as exc:
                raise AssertionError(
                    f"Traffic never started after Start → Continue (attempt {attempt}). "
                    f"Earlier rejections: {rejections!r}. On-screen toasts: {self.toasts()!r}"
                ) from exc
            if rejection is None:
                return
            rejections.append(rejection[:300])
        raise AssertionError(f"Start rejected on all {attempts} attempts: {rejections!r}")

    def try_start(self, timeout: int = 90_000) -> Optional[str]:
        """Click Start once on a testbed the unit may refuse: None once its
        traffic runs, or the refusal it shows ("Activating "<name>" failed:
        config validation failed: ...")."""
        self.dismiss_toasts()
        rejection = self._click_start(self.start_button, timeout)
        if rejection:
            self.dismiss_toasts()  # a long one covers "← Dashboard"
        return rejection

    def _rejected_toast(self):
        return self.page.locator(".toast").filter(has_text=re.compile(r"Activating .* failed")).first

    def _click_start(self, start_button, timeout: int):
        """One Start, with "Testbed is Inactive" confirmed: None once traffic
        runs (a Stop button appears), or the refusal's text."""
        title = self.page.get_by_text(START_POPUP_TITLE, exact=True)
        stop = self.page.get_by_role("button", name="Stop", exact=True).first
        start_button.click()
        # Already active + synced testbeds skip the popup and start directly.
        try:
            title.wait_for(state="visible", timeout=5_000)
        except PlaywrightTimeoutError:
            pass
        else:
            self.page.get_by_role("button", name="Continue").click()
            expect(title).to_be_hidden()
        rejected = self._rejected_toast()
        expect(stop.or_(rejected)).to_be_visible(timeout=timeout)
        return None if stop.is_visible() else rejected.inner_text()

    # --- Options menu -------------------------------------------------
    def options_item(self, label: str):
        """An item of the header's Options menu ("Stop", "Deactivate", "Delete
        testbed", ...), with the menu opened to show it. An item that can't be
        used now is aria-disabled and says why in its data-tt."""
        menu = self.page.get_by_role("menu", name="Options")
        if not menu.is_visible():
            self.page.get_by_role("button", name="Options", exact=True).click()
        return menu.get_by_role("menuitem", name=re.compile(rf"^{re.escape(label)}\b"))

    def close_options(self) -> None:
        self.page.keyboard.press("Escape")
        expect(self.page.get_by_role("menu", name="Options")).to_be_hidden()

    def deactivate(self) -> None:
        """Options -> Deactivate: takes the testbed off the unit (which frees
        its ports) and keeps the configuration. Its traffic has to be stopped
        first: until then the item is disabled (5.0.35)."""
        self.options_item("Deactivate").click()
        expect(self.page.locator(".toast").filter(has_text="deactivated")).to_be_visible(timeout=30_000)
        expect(self.start_button).to_be_enabled(timeout=15_000)


class TestbedEditorPage(EditorBar):
    """The Traffic Engine config editor: 1 Ports, 2 Network Configuration,
    3 Streams, 4 Traffic and Load Profile, and the bottom bar."""

    __test__ = False  # not a pytest test class, despite the name

    STEP_TITLES = {1: "Ports", 2: "Network Configuration", 3: "Streams", 4: "Traffic and Load Profile"}

    # --- 1 Ports ------------------------------------------------------
    # Since 5.0.14: a row per port whose checkbox is "Add Port N on this
    # unit" (off) / "Remove Port N on this unit" (on); the row's name starts
    # with that label. A port in use gets a letter (A, B, ...). Line rate is
    # "Bandwidth for port <letter>" + a "Unit" select (Gbps / Mbps / bps).
    # Direction and peer left the port: each stream has its own source,
    # destination and direction.
    def port_toggle(self, port):
        return self.page.get_by_role(
            "checkbox", name=re.compile(rf"^(Add|Remove) {re.escape(port_label(port))} on this unit$")
        )

    def port_row(self, port):
        # Anchored on the toggle's label: other rows' text can mention this port.
        return self.page.get_by_role(
            "row", name=re.compile(rf"^(Add|Remove) {re.escape(port_label(port))} on this unit\b")
        )

    def set_port_enabled(self, port, enabled: bool = True) -> None:
        self.open_step(1)
        use = self.port_toggle(port)
        if use.is_checked() != enabled:
            # The checkbox is visually replaced by a toggle track; click its wrapper.
            use.locator("xpath=..").click()
        expect(use).to_be_checked(checked=enabled)

    def port_letter(self, port) -> str:
        """The letter the editor gives an enabled port (A, B, ... in the
        order they were turned on); streams name their ends by it
        ("A/A1 · ...")."""
        self.open_step(1)
        tag = self.port_row(port).get_by_role("button", name=re.compile(r"^Port \w+: change the label"))
        return re.match(r"^Port (\w+):", tag.get_attribute("aria-label")).group(1)

    def bandwidth_field(self, port):
        """An enabled port's Bandwidth value (read-only until unlocked)."""
        return self.port_row(port).get_by_role("textbox", name=re.compile(r"^Bandwidth for port "))

    def bandwidth_unit(self, port):
        return self.port_row(port).get_by_role("combobox", name="Unit")

    def link_speed_switch(self, port):
        """On: bandwidth uses the whole link; click to unlock Bandwidth
        (it keeps aria-checked="true" either way)."""
        return self.port_row(port).get_by_role("switch", name=re.compile(r"^Link speed"))

    def set_line_rate(self, port, rate, unit: str = "Gbps") -> None:
        """The port's Bandwidth (what it sends, at most its link speed).
        Units are Gbps / Mbps / bps; Kbps is converted to bps."""
        rate = float(rate)
        if unit.lower() == "kbps":
            rate, unit = rate * 1000, "bps"
        text = number_text(rate)
        field = self.bandwidth_field(port)
        # Read-only while the Link speed switch says "bandwidth uses all of it".
        if not field.is_editable():
            self.link_speed_switch(port).click()
        expect(field).to_be_editable()
        self.bandwidth_unit(port).select_option(unit)
        field.fill(text)
        field.press("Tab")
        expect(field).to_have_value(text)

    def set_peer(self, port, peer) -> None:
        """There is no port peer since 5.0.14: a stream names its source and
        destination (add_stream's `source` / `destination`)."""
        if peer is not None:
            raise NotImplementedError(
                f"{port_label(port)} peer {peer}: ports have no peer since 5.0.14; "
                "pass source/destination to add_stream"
            )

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
        """Step 1's "Network profile" select (step 2 repeats it)."""
        return self.page.get_by_role("combobox", name="Network profile").first

    def network_profile_options(self) -> List[str]:
        """"None (set up by hand)", then every saved profile, other people's too."""
        return self.network_profile_select().locator("option").all_inner_texts()

    def selected_network_profile(self) -> Locator:
        return self.network_profile_select().locator("option:checked")

    def save_as_button(self) -> Locator:
        return self.page.get_by_role("button", name="Save as", exact=True)

    def save_network_profile(self, name: str) -> None:
        """Step 1's "Save as": the current ports and hosts as profile `name`
        (16 chars at most; the field cuts longer names)."""
        assert len(name) <= 16, f"Profile name {name!r} is over the field's 16 chars"
        self.open_step(1, only=True)
        self.save_as_button().click()
        dialog = self.page.get_by_role("dialog", name="Save as a new network profile")
        field = dialog.get_by_role("textbox", name="Name")
        field.fill(name)
        expect(field).to_have_value(name)
        dialog.get_by_role("button", name="Save profile").click()
        expect(dialog).to_be_hidden()
        expect(self.network_profile_select().locator("option", has_text=name)).to_have_count(1)

    def select_network_profile(self, name: str) -> None:
        self.open_step(1, only=True)
        self.network_profile_select().select_option(label=name)
        expect(self.selected_network_profile()).to_have_text(name)

    # --- 2 Network Configuration ----------------------------------------
    # One row per host (A1, B1, ...): "IP address", "Prefix" (/16-/32),
    # "Source MAC", "Gateway IP"; a port's first host row is named after the
    # port. No per-port destination: a stream picks its destination host,
    # and a two-port stream defaults to the other port's host.
    def set_network_view(self, view: str) -> None:
        """5.0.13's Table / Cards toggle. Since 5.0.14 there is only the table."""
        self.open_step(2)
        if view != "Table":
            raise NotImplementedError(f"step 2 {view!r} view: there is only the host table since 5.0.14")

    def network_row(self, port):
        """The first host row of `port` in step 2, found by the hardware
        port's name as a whole word ("Port 1", never "Port 10"). That is the
        stable part of the row's name: 5.0.35 put a "Select port A" checkbox
        before it and an "<n> host(s)" count between the label button and it
        ("Select port A Port A: change the label or its colour 1 host Port 1
        Link up. ..."). A second match is a strict-mode error, not a guess."""
        return self.page.get_by_role("row", name=re.compile(rf"(?:^|\s){re.escape(port_label(port))}(?=\s|$)"))

    def host_details(self, port):
        """Expand the "More" panel of `port`'s first host and return it
        (Address with Hosts / IP step, MAC, Routing, Tagging)."""
        self.open_step(2)
        row = self.network_row(port)
        more = row.get_by_role("button", name=re.compile(r"^More settings for "))
        if more.get_attribute("aria-expanded") != "true":
            more.click()
        expect(more).to_have_attribute("aria-expanded", "true")
        # The panel is the next row in the host's own rowgroup.
        return row.locator("xpath=..").get_by_role("row", name=re.compile(r"^Address "))

    def close_host_details(self, port) -> None:
        more = self.network_row(port).get_by_role("button", name=re.compile(r"^More settings for "))
        if more.get_attribute("aria-expanded") == "true":
            more.click()
        expect(more).not_to_have_attribute("aria-expanded", "true")

    # One field of the port's first host each, for a test to read or fill. The
    # first three are in the host's row: step 2 has to be open. The rest are in
    # its More panel, and open step 2 and the panel if they're closed; to check
    # that an edit leaves the panel open, get the locators before it.
    def ip_address_field(self, port):
        return self.network_row(port).get_by_role("textbox", name="IP address")

    def source_mac_field(self, port):
        return self.network_row(port).get_by_role("textbox", name="Source MAC")

    def prefix_select(self, port):
        """Values are "29", labels "/29"."""
        return self.network_row(port).get_by_role("combobox", name="Prefix")

    def host_count_field(self, port):
        return self.host_details(port).get_by_role("textbox", name="Hosts", exact=True)

    def ip_step_field(self, port):
        return self.host_details(port).get_by_role("textbox", name="IP step per host")

    def host_alert(self, port):
        """What the editor says is wrong with the host's settings."""
        return self.host_details(port).get_by_role("alert")

    def set_gateway_mode(self, port, mode: str) -> None:
        """How the port's first host finds its gateway: "None", "Static" (a
        Gateway IP and a Gateway MAC) or "ARP" (a Gateway IP only)."""
        button = self.host_details(port).get_by_role("group", name="Gateway").get_by_role(
            "button", name=mode, exact=True
        )
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")

    def gateway_field(self, port, what: str):
        """The host's "Gateway IP" or "Gateway MAC", in its More panel; there
        only in the gateway modes that use it."""
        return self.host_details(port).get_by_role("textbox", name=f"Gateway {what}", exact=True)

    def _tagging(self, port):
        return self.host_details(port).get_by_role("group", name="Tagging")

    def tagging_options(self, port) -> List[str]:
        return self._tagging(port).get_by_role("button").all_inner_texts()

    def tagging_button(self, port, name: str):
        """`name`: one of tagging_options(). The picked one is aria-pressed."""
        return self._tagging(port).get_by_role("button", name=name)

    def vlan_id_field(self, port):
        return self.host_details(port).get_by_role("textbox", name="VLAN ID")

    def vlan_priority_select(self, port):
        return self.host_details(port).get_by_role("combobox", name="Priority (PCP)")

    def set_port_address(self, port, ip: str, cidr, dst_ip: str = None, gateway_ip: str = None) -> None:
        """The port's first host: IP + /cidr (16-32), and optionally its
        gateway IP (the next hop for traffic off its subnet). `dst_ip` is
        accepted for older callers and not set: a stream addresses its
        destination host (by default the other port's). An IPv6 address
        makes it an IPv6 host (prefixes /32 to /128)."""
        if ":" in ip:
            if gateway_ip:
                raise NotImplementedError("a gateway for an IPv6 host: not in the library yet")
            self._set_ipv6_address(port, ip, cidr)
            return
        self.open_step(2)
        row = self.network_row(port)
        src = self.ip_address_field(port)
        src.fill(ip)
        src.press("Tab")
        expect(src).to_have_value(ip)
        prefix = self.prefix_select(port)
        prefix.select_option(str(cidr).lstrip("/"))
        expect(prefix).to_have_value(str(cidr).lstrip("/"))
        if gateway_ip:
            gw = row.get_by_role("textbox", name=re.compile(r"^Gateway IP"))
            # The first click on an empty field fills in a suggested gateway
            # (e.g. 10.0.1.1); typing before it lands would append to it.
            if not gw.input_value():
                gw.click()
                expect(gw).not_to_have_value("")
            gw.fill(gateway_ip)
            gw.press("Tab")
            expect(gw).to_have_value(gateway_ip)

    def _set_ipv6_address(self, port, ip: str, cidr) -> None:
        """An IPv6 host is set in its More panel: in the host's row the
        address is plain text then. Its streams switch to IPv6 with it, and
        read as "to fix" while the other end is still IPv4."""
        details = self.host_details(port)
        mode = details.get_by_role("group", name="IP assignment").get_by_role("button", name="IPv6", exact=True)
        mode.click()
        expect(mode).to_have_attribute("aria-pressed", "true")
        prefix = details.get_by_role("combobox", name="Prefix length")
        prefix.select_option(label=f"/{str(cidr).lstrip('/')}")
        address = details.get_by_role("textbox", name="IP address", exact=True)
        address.fill(ip)
        address.press("Tab")
        expect(address).to_have_value(ip)
        expect(address).not_to_have_attribute("aria-invalid", "true")
        self.close_host_details(port)

    def set_host_count(self, port, hosts: int) -> None:
        """How many hosts the port's first host row stands for: "Hosts" in
        its More panel, consecutive addresses from its IP, up to what the
        prefix holds ("32 / 128" on a /25). A stream from that host then
        shows "<ip> ×N"."""
        field = self.host_count_field(port)
        field.fill(str(hosts))
        field.press("Tab")
        expect(field).to_have_value(str(hosts))
        if field.get_attribute("aria-invalid") == "true":
            limit = field.locator("xpath=..").inner_text().replace("\n", " ")
            raise ValueError(f"{port_label(port)}: the editor rejects {hosts} hosts ({limit!r})")
        self.close_host_details(port)

    def set_addressing(self, ports, ips, cidr) -> None:
        """Each port's first host gets its IP on a /cidr. Streams between
        them address each other's host, so nothing else to set."""
        for port, ip in zip(ports, ips):
            self.set_port_address(port, ip, cidr)

    # --- 3 Streams ----------------------------------------------------
    def stream_rows(self):
        """One row per stream, in add order (each has a "Name of stream N" field)."""
        return self.page.get_by_role("row").filter(
            has=self.page.get_by_role("textbox", name=re.compile(r"^Name of stream \d+$"))
        )

    def stream_name(self, index: int):
        """The name field of the `index`-th stream row (0-based)."""
        return self.stream_rows().nth(index).get_by_role("textbox", name=re.compile(r"^Name of stream \d+$"))

    def stream_frame_size(self, index: int):
        return self.stream_rows().nth(index).get_by_role("textbox", name="Frame size in bytes")

    def stream_button(self, index: int, action: str):
        """A stream row's "Duplicate" / "Remove" / "Protocol" / "Source" /
        "Destination" / "Direction" button."""
        return self.stream_rows().nth(index).get_by_role("button", name=re.compile(rf"^{action}\b"))

    def add_stream(self, protocol: str, quantity: int = 1, name: str = None,
                   source=None, destination=None, both_ways: bool = None) -> None:
        """Add `quantity` streams of `protocol` (its name in the Add streams
        catalog: "UDP", "TCP", "ICMP", "DNS", "NTP", "ARP", "VXLAN", ...).
        Each "Add a <P> stream" click queues one; "Create N stream(s)" adds
        them. `name` names one stream, or prefixes several ("<name>-1",
        "<name>-2", ...; the app's own default is "udp-1", "udp-2", ...).

        Left unset, the dialog's own route applies: first port's host to
        the second's, both ways. `source` / `destination` (port numbers)
        pick other ports' first hosts, `both_ways=False` makes the new
        streams one way, source to destination. set_stream_direction()
        changes a stream's direction afterwards."""
        self.open_step(3)
        rows = self.stream_rows()
        before = rows.count()
        self.page.get_by_role("button", name="Add stream", exact=True).click()
        dialog = self.page.get_by_role("dialog", name="Add streams")
        if source is not None:
            self._select_host(dialog.get_by_role("combobox", name="Source"), source)
        if destination is not None:
            self._select_host(dialog.get_by_role("combobox", name="Destination"), destination)
        if both_ways is not None:
            toggle = dialog.get_by_role("button", name=re.compile(r"^Direction for new streams"))
            wanted = "both ways" if both_ways else "one way"
            if not toggle.get_attribute("aria-label").endswith(wanted):
                toggle.click()
            expect(toggle).to_have_attribute("aria-label", f"Direction for new streams: {wanted}")
        # The catalog's groups collapse; the search shows the protocol wherever it is.
        dialog.get_by_role("textbox", name="Find a protocol").fill(protocol)
        add = dialog.get_by_role("button", name=re.compile(rf"^Add an? {re.escape(protocol)} stream$"))
        names = dialog.get_by_role("textbox", name="Stream name")
        for i in range(quantity):
            add.click()
            expect(names).to_have_count(i + 1)
        if name:
            for i in range(quantity):
                names.nth(i).fill(name if quantity == 1 else f"{name}-{i + 1}")
        dialog.get_by_role("button", name=re.compile(r"^Create \d+ streams?$")).click()
        expect(dialog).to_have_count(0)
        expect(rows).to_have_count(before + quantity)

    @staticmethod
    def _select_host(select, port) -> None:
        """Pick `port`'s first host in an Add streams Source/Destination
        <select> (one optgroup per port, "Port A · Port 3")."""
        option = select.locator(f'optgroup[label$="· {port_label(port)}"] option').first
        value = option.get_attribute("value")
        select.select_option(value)
        expect(select).to_have_value(value)

    def stream_end_options(self, index: int, end: str) -> dict:
        """The hosts the `index`-th stream's "Source" or "Destination" list
        offers, {"A1": True, "B1": False, "External": True}: False for one
        that can't be picked. Leaves the list closed."""
        self.open_step(3)
        self.stream_button(index, end).click()
        options = self.page.get_by_role("listbox").get_by_role("option")
        expect(options.first).to_be_visible()
        offered = {o.inner_text().split("\n")[0].strip(): o.get_attribute("aria-disabled") != "true"
                   for o in options.all()}
        self.page.keyboard.press("Escape")
        expect(options).to_have_count(0)
        return offered

    # A bulk edit's Direction buttons, by which end of the row's path sends.
    BULK_DIRECTIONS = ("Left sends", "Right sends", "Both ways")

    def edit_all_streams(self, frame_size: int = None, load_pct=None, direction: str = None) -> None:
        """Select every stream and change them together in the "Edit N
        streams" dialog: frame size in bytes, load in % of the port, and / or
        direction (one of BULK_DIRECTIONS). What isn't given stays as each
        stream has it. The selection is cleared afterwards. Needs two streams
        or more: for one, the toolbar opens that stream's own editor."""
        self.open_step(3)
        count = self.stream_rows().count()
        every = self.page.get_by_role("checkbox", name="Select every stream shown")
        every.locator("xpath=..").click()  # a styled checkbox: the input itself is hidden
        expect(every).to_be_checked()
        self.page.get_by_role("button", name=f"Edit {count} streams", exact=True).click()
        dialog = self.page.get_by_role("dialog", name=f"Edit {count} streams")
        for what, value, field in (("Frame size", frame_size, "First size (bytes)"),
                                   ("Load", load_pct, "Load (% of the port)"),
                                   ("Direction", direction, None)):
            if value is None:
                continue
            change = dialog.get_by_role("checkbox", name=f"Change {what}")
            change.locator("xpath=..").click()
            expect(change).to_be_checked()
            if field:
                dialog.get_by_role("textbox", name=field).fill(number_text(value))
            else:
                button = dialog.get_by_role("button", name=value, exact=True)
                button.click()
                expect(button).to_have_attribute("aria-pressed", "true")
        dialog.get_by_role("button", name=f"Apply to {count} streams", exact=True).click()
        expect(dialog).to_have_count(0)
        if every.is_checked():
            every.locator("xpath=..").click()

    def set_all_frame_sizes(self, size: int) -> None:
        """Every stream's frame size, one row at a time, so that a size the
        editor rejects names its stream (edit_all_streams sets them at once)."""
        for i in range(self.stream_rows().count()):
            self.set_stream_frame_size(i, size)

    def set_stream_direction(self, index: int, direction: str = "bidirectional") -> None:
        """Direction of the `index`-th stream (0-based): "bidirectional"
        (both ends send) or "<from>-><to>", e.g. "1->2" (only Port 1 sends).

        The row's Direction button cycles both ways -> source to destination
        -> swapped (destination to source) -> both ways; its label says which
        ("Both ends send to each other" / "Source sends to destination"), and
        the Source button names the sending port's letter ("Source: A/...")."""
        one_way = parse_direction(direction)
        letters = {p: self.port_letter(p) for p in one_way} if one_way else {}
        self.open_step(3)
        toggle = self.stream_button(index, "Direction")
        source = self.stream_button(index, "Source")
        destination = self.stream_button(index, "Destination")

        def ends():
            """None while both ends send, else (sender letter, receiver letter)."""
            if "Both ends send" in toggle.get_attribute("aria-label"):
                return None
            letter = lambda b, side: re.match(rf"^{side}: (\w+)/", b.get_attribute("aria-label")).group(1)
            return letter(source, "Source"), letter(destination, "Destination")

        wanted = (letters[one_way[0]], letters[one_way[1]]) if one_way else None
        for _ in range(3):
            if ends() == wanted:
                break
            label = toggle.get_attribute("aria-label")
            toggle.click()
            expect(toggle).not_to_have_attribute("aria-label", label)
        assert ends() == wanted, (
            f"stream {index + 1}: wanted {direction!r} ({wanted}), the row shows {ends()} "
            f"({toggle.get_attribute('aria-label')!r})"
        )

    def set_stream_frame_size(self, index: int, size: int) -> None:
        """Frame size of the `index`-th stream row (0-based, in add order).
        ValueError, quoting the editor's message, for a size it rejects."""
        self.open_step(3)
        field = self.stream_frame_size(index)
        field.fill(str(size))
        field.press("Tab")
        expect(field).to_have_value(str(size))
        if field.get_attribute("aria-invalid") == "true":
            raise ValueError(f"stream {index + 1}: the editor rejects frame size {size} "
                             f"({self.frame_size_error(index)!r})")

    def frame_size_error(self, index: int):
        """The `index`-th stream's frame-size error, e.g. "Frame size must be
        74 to 9216 bytes" (HTTP, 5.0.16), shown as a tooltip on hover; None
        when the size is valid."""
        field = self.stream_frame_size(index)
        if field.get_attribute("aria-invalid") != "true":
            return None
        field.hover()
        tip = self.page.get_by_text(re.compile(r"^Frame size must be"))
        expect(tip).to_be_visible()
        return tip.inner_text().strip()

    def open_protocol_stack(self, index: int) -> Locator:
        """Open the `index`-th stream's protocol-stack editor from its row and
        return the dialog ("Edit stream N" since 5.0.34, "Protocol stack of
        stream N" before)."""
        self.stream_button(index, "Protocol").click()
        stack = self.page.get_by_role("dialog", name=re.compile(rf"^(Protocol stack of|Edit) stream {index + 1}$"))
        expect(stack).to_be_visible()
        return stack

    def stack_layers(self, stack: Locator) -> List[str]:
        """The open dialog's frame layout, outermost first: ["Eth", "IPv4", "UDP", "Payload"]."""
        layout = stack.get_by_role("group", name=re.compile(r"^Frame layout"))
        return [text.split()[0] for text in layout.get_by_role("button").all_inner_texts()]

    def stack_layer(self, stack: Locator, summary: str) -> Locator:
        """The layer's button, by the start of its text: "L4 UDP Ports 10000 to 20000"."""
        return stack.get_by_role("button", name=re.compile(rf"^{re.escape(summary)}"))

    def stack_mac(self, stack: Locator, end: str) -> Locator:
        """The "Source" or "Destination" MAC the frame carries: its host's
        address, in the open dialog's Ethernet layer."""
        field = stack.get_by_role("combobox", name=re.compile(rf"^{end} MAC of "))
        if not field.count():
            self.stack_layer(stack, "L2 Ethernet").click()
        return field

    def close_protocol_stack(self, stack: Locator) -> None:
        stack.get_by_role("button", name="Done", exact=True).click()
        expect(stack).to_be_hidden()

    # --- 4 Traffic and Load Profile -------------------------------------
    # "Run Length" and "Traffic Load" are cards whose settings are collapsed
    # (_open_settings). Run Length's are a radiogroup Until stopped / Fixed
    # time / Ramp. Fixed time: "Run for" +
    # unit. Ramp: "Ramp up" / "Hold" / "Ramp down", each with a unit; Run for
    # = up + hold + down, and a ramp's seconds come out of Hold. The card's
    # Hours / Minutes / Seconds show the total.
    def open_load_profile(self) -> None:
        self.open_step(4)
        expect(self.page.get_by_text("Run Length", exact=True)).to_be_visible(timeout=10_000)

    def _open_settings(self, card: str) -> None:
        """Expand a step 4 card ("Run Length", "Traffic Load"): each is
        collapsed behind its "<card>: show the settings" button (5.0.16)."""
        self.open_load_profile()
        toggle = self.page.get_by_role("button", name=re.compile(rf"^{card}: (show|hide) the settings$"))
        if toggle.get_attribute("aria-expanded") != "true":
            toggle.click()
        expect(toggle).to_have_attribute("aria-expanded", "true")

    def run_length_options(self):
        return self.page.get_by_role("radiogroup", name="How long traffic runs")

    def run_length(self, option: str):
        """The "Until stopped" / "Fixed time" / "Ramp" radio, with the Run
        Length settings opened to show it."""
        self._open_settings("Run Length")
        return self.run_length_options().get_by_role("radio", name=re.compile(rf"^{option}\b"))

    def _run_mode(self, mode: str):
        """Pick a run mode in the Run Length settings; returns the radio."""
        radio = self.run_length(mode)
        radio.click()
        expect(radio).to_have_attribute("aria-checked", "true")
        return radio

    def ramp_field(self, label: str):
        """"Ramp up" / "Hold" / "Ramp down" seconds (shown with Ramp)."""
        return self.page.get_by_role("textbox", name=label, exact=True)

    def run_for_field(self):
        """The "Run for" field: the whole run, ramps included."""
        return self.page.get_by_role("textbox", name="Run for", exact=True)

    def _set_seconds(self, label: str, seconds: int) -> None:
        self.page.get_by_role("combobox", name=f"{label} unit").select_option("s")
        field = self.page.get_by_role("textbox", name=label, exact=True)
        field.fill(str(seconds))
        field.press("Tab")
        expect(field).to_have_value(str(seconds))

    def total_run_time(self) -> int:
        """The Run Length total, in seconds (its Hours : Minutes : Seconds)."""
        parts = [int(self.page.get_by_role("textbox", name=n, exact=True).input_value() or 0)
                 for n in ("Hours", "Minutes", "Seconds")]
        return parts[0] * 3600 + parts[1] * 60 + parts[2]

    def set_load_profile_enabled(self, enabled: bool = True) -> None:
        """Enabled = ramp mode; disabled = run until stopped."""
        self._run_mode("Ramp" if enabled else "Until stopped")

    def set_ramp(self, up: int, hold: int, down: int) -> None:
        """Ramp mode with these phases (seconds), so the run ends on its own
        after up + hold + down."""
        self._run_mode("Ramp")
        # Editing a ramp keeps the total and moves Hold to match; only Hold
        # changes the total. So the ramps first, Hold last.
        for label, secs in (("Ramp up", up), ("Ramp down", down), ("Hold", hold)):
            self._set_seconds(label, secs)
        assert self.total_run_time() == up + hold + down, (
            f"run length {self.total_run_time()} s, expected {up + hold + down} s"
        )

    def set_duration(self, seconds: int) -> None:
        """Run at full rate for `seconds`, then stop (Fixed time)."""
        self._run_mode("Fixed time")
        self._set_seconds("Run for", seconds)
        assert self.total_run_time() == seconds, (
            f"run length {self.total_run_time()} s, expected {seconds} s"
        )

    def stream_share(self, stream: str, port_letter: str = "A"):
        """Traffic Load: stream `stream`'s share of a port. Empty while on
        Auto, when the placeholder shows the computed share."""
        self._open_settings("Traffic Load")
        return self.page.get_by_role("textbox", name=f"{stream}: share of port {port_letter}", exact=True)

    def streams_sharing(self, port_letter: str) -> List[str]:
        """Traffic Load: the streams that send from this port, in list order."""
        self._open_settings("Traffic Load")
        label = f": share of port {port_letter}"
        fields = self.page.get_by_role("textbox", name=re.compile(rf"{label}$"))
        return [name[: -len(label)] for name in fields.evaluate_all("es => es.map(e => e.getAttribute('aria-label'))")]

    def show_load_as(self, unit: str) -> None:
        """Traffic Load's "Show load as" toggle: "%", "Gbps" or "Mbps"."""
        self._open_settings("Traffic Load")
        button = self.page.get_by_role("group", name="Show load as").get_by_role("button", name=unit, exact=True)
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")

    def _tx_burst_group(self):
        """Step 1's TX Burst control ("−", the field, "+"). 5.0.35 moved it
        out of step 4's Traffic Load settings into the Ports step's
        "Advanced" section (a <details>, shown once a port is enabled, open
        only when a value is set) and counts it in frames, not packets.
        Opens that section when it is closed."""
        self.open_step(1)
        group = self.page.get_by_role("group", name="TX Burst", include_hidden=True)
        advanced = group.locator("xpath=ancestor::details[1]")
        if advanced.get_attribute("open") is None:
            # <summary> has no ARIA role: its "Advanced" text is the toggle.
            advanced.get_by_text("Advanced", exact=True).click()
        expect(advanced).to_have_attribute("open", "")
        return group

    def tx_burst(self):
        """The "TX Burst in frames, 1 to 32" field: blank means the device
        default, shown as placeholder 32."""
        return self._tx_burst_group().get_by_role("textbox", name=re.compile(r"^TX Burst in frames"))

    def tx_burst_step(self, more: bool = True):
        """TX Burst's "+" ("One frame more") or "−" ("One frame fewer")."""
        return self._tx_burst_group().get_by_role("button", name="One frame more" if more else "One frame fewer")


def _is_testbed_save(response) -> bool:
    """The editor's Save: PUT /ctrl/v1/tests/<name> (or the unit-scoped form)."""
    return response.request.method == "PUT" and bool(
        re.search(r"/ctrl/v1/(units/[^/]+/)?tests/[^/?]+$", response.url)
    )
