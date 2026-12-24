"""The Session Strike config editor (NTG 5.0.34): 1 Network & Port
Configuration, 2 Streams, 3 Traffic and Load Profile, and the bottom bar it
shares with the Traffic Engine editor (EditorBar: Save, Start).

A Session Strike testbed uses one or two ports. Each has a role: the Client
opens connections, the Server answers them. With one Client port alone a
stream's "Target IP" names an external server; with one Server port alone
it only listens.

Since 5.0.34 a testbed holds any number of streams, each its own card in
step 2 (one L7 protocol per stream). Streams are addressed by index, in the
order they were added (0 = the first); leave the index out for the newest.
The editor has no Advanced switch any more: every field is always shown.
V-Hosts moved from the stream to the port.
"""
import re

from playwright.sync_api import expect

from libraries.base_page import number_text, port_label
from libraries.testbed_editor_page import EditorBar

PROTOCOLS = ("HTTP", "HTTPS", "FTP", "SMTP", "QUIC")
ROLES = ("Client", "Server")
SIZE_UNITS = ("B", "KB", "MB", "GB")

# stream option -> accessible name of its field in the stream's card. A
# compiled pattern where the name carries the current unit ("File size GB",
# "Think ms") or differs by protocol.
_TEXT_FIELDS = {
    "target_ip": "Target IP",                 # one Client port alone: the external server
    "port": "Port",                           # destination port; empty = the protocol's default
    "path": "Path",                           # HTTP, HTTPS, FTP
    "certificate": "Certificate",             # HTTPS
    "key": "Key",                             # HTTPS
    "user": "FTP user",                       # FTP
    "password": "FTP pass",                   # FTP
    "ehlo": "EHLO",                           # SMTP
    "mail_from": "MAIL FROM",                 # SMTP
    "rcpt_to": "RCPT TO",                     # SMTP
    "hostname": "Server hostname",            # SMTP ("Hostname" before 5.0.34)
    "connections": "Connections",             # "Concurrent" before 5.0.34
    "requests_per_connection": "Requests per connection",   # HTTP, HTTPS
    # 0 = no limit. HTTP, HTTPS and QUIC say "Max requests", FTP "Max
    # transfers", SMTP "Max messages".
    "max_requests": re.compile(r"^Max (requests|transfers|messages)$"),
    "file_size": re.compile(r"^File size\b"),
    "think_ms": re.compile(r"^Think\b"),
    "ramp_ms": re.compile(r"^Ramp\b"),        # not on QUIC
    "delay_ms": re.compile(r"^Delay\b"),
}
_SELECTS = {"method": "Method", "http_version": "HTTP Version", "size_unit": "Size unit"}
_CHECKBOXES = {"randomize": "Randomize"}
# Older scripts' names for the same fields.
_ALIASES = {"concurrent": "connections"}
STREAM_OPTIONS = tuple(_TEXT_FIELDS) + tuple(_SELECTS) + tuple(_CHECKBOXES) + tuple(_ALIASES)
# Gone in 5.0.34, with where they went, so an old script fails with a reason.
_REMOVED_OPTIONS = {
    "keep_alive": "Keep-alive is gone; use requests_per_connection",
    "tls": "the TLS switch is gone; an HTTPS stream is always TLS",
    "vhosts": "V-Hosts moved to the port: port_network's \"vhosts\" or set_virtual_hosts()",
}

# Pass/fail rules in step 3 ("Test Evaluation"): the editor's labels.
RULE_METRICS = ("Connection errors", "Average connections/s")
RULE_SIDES = {"client": "Client side", "server": "Server side"}
RULE_OPS = ("at most", "at least")


class SessionStrikeEditorPage(EditorBar):
    __test__ = False  # not a pytest test class

    STEP_TITLES = {1: "Network & Port Configuration", 2: "Streams", 3: "Traffic and Load Profile"}

    def __init__(self, page):
        super().__init__(page)
        self.main = page.get_by_role("main")

    # --- 1 Network & Port Configuration --------------------------------
    # A row per port: checkbox "Add Port N" (off) / "Remove Port N" (on),
    # a "Port N role" group (Client / Server), "Port N IP address",
    # "Port N prefix length" (/1-/30 since 5.0.34), "Port N virtual hosts"
    # (1-255) and a gateway field.
    def port_toggle(self, port):
        return self.page.get_by_role(
            "checkbox", name=re.compile(rf"^(Add|Remove) {re.escape(port_label(port))}$")
        )

    def port_row(self, port):
        return self.page.get_by_role(
            "row", name=re.compile(rf"^(Add|Remove) {re.escape(port_label(port))}(?!\d)")
        )

    def set_port_enabled(self, port, enabled: bool = True) -> None:
        self.open_step(1)
        use = self.port_toggle(port)
        if use.is_checked() != enabled:
            # The checkbox is visually replaced by a toggle track; click its wrapper.
            use.locator("xpath=..").click()
        expect(use).to_be_checked(checked=enabled)

    def enabled_ports(self) -> list:
        """Port numbers on in step 1, in port order."""
        self.open_step(1)
        boxes = self.page.get_by_role("checkbox", name=re.compile(r"^Remove Port \d+$"))
        return [int(re.search(r"\d+", label).group()) for label in
                boxes.evaluate_all("bs => bs.map(b => b.getAttribute('aria-label'))")]

    def role_button(self, port, role: str):
        return self.page.get_by_role("group", name=f"{port_label(port)} role").get_by_role(
            "button", name=role, exact=True
        )

    def port_role(self, port) -> str:
        """"Client" or "Server": the pressed button of an enabled port."""
        self.open_step(1)
        for role in ROLES:
            if self.role_button(port, role).get_attribute("aria-pressed") == "true":
                return role
        raise AssertionError(f"{port_label(port)} has no role pressed (is the port on?)")

    def set_port_role(self, port, role: str) -> None:
        """Client or Server. With two ports on, giving one a role gives the
        other port the opposite one. A port's default address follows its
        role (Client 10.0.0.2, Server 10.0.0.3, swapping with the roles), so
        set roles before addresses."""
        if role not in ROLES:
            raise ValueError(f"{port_label(port)} role {role!r}: use one of {ROLES}")
        self.open_step(1)
        button = self.role_button(port, role)
        if button.get_attribute("aria-pressed") != "true":
            button.click()
        expect(button).to_have_attribute("aria-pressed", "true")

    def prefix_select(self, port):
        return self.page.get_by_role("combobox", name=f"{port_label(port)} prefix length", exact=True)

    def set_port_address(self, port, ip: str, cidr, gateway_ip: str = None) -> None:
        """The port's IP + /cidr, and optionally its gateway (the next hop
        for a server off its subnet). ValueError, naming the editor's range,
        for a prefix it doesn't offer (5.0.34: /1 to /30)."""
        self.open_step(1)
        prefix = str(cidr).lstrip("/")
        select = self.prefix_select(port)
        offered = select.locator("option").evaluate_all("os => os.map(o => o.value)")
        if prefix not in offered:
            raise ValueError(
                f"{port_label(port)} /{prefix}: Session Strike prefixes are /{offered[0]} to /{offered[-1]}"
            )
        label = port_label(port)
        src = self.page.get_by_role("textbox", name=f"{label} IP address", exact=True)
        src.fill(ip)
        src.press("Tab")
        expect(src).to_have_value(ip)
        select.select_option(prefix)  # values are "29", labels "/29"
        expect(select).to_have_value(prefix)
        if gateway_ip:
            gw = self.port_row(port).get_by_role("textbox", name=re.compile(r"^Gateway IP"))
            # The first click on an empty field fills in a suggested gateway
            # (e.g. 10.10.10.1); typing before it lands would append to it.
            if not gw.input_value():
                gw.click()
                expect(gw).not_to_have_value("")
            gw.fill(gateway_ip)
            gw.press("Tab")
            expect(gw).to_have_value(gateway_ip)

    def virtual_hosts_field(self, port):
        return self.page.get_by_role("spinbutton", name=f"{port_label(port)} virtual hosts", exact=True)

    def set_virtual_hosts(self, port, count: int) -> None:
        """How many virtual hosts the port stands for (1-255; a stream
        setting before 5.0.34)."""
        self.open_step(1)
        field = self.virtual_hosts_field(port)
        field.fill(str(int(count)))
        field.press("Tab")
        expect(field).to_have_value(str(int(count)))

    # --- 2 Streams ------------------------------------------------------
    # One card per stream. A card has no role or name of its own (the
    # stream's heading is a role="button" div inside it), so its class is
    # the one fallback: .ss-uni-row.
    def stream_cards(self):
        return self.main.locator(".ss-uni-row")

    def stream_count(self) -> int:
        self.open_step(2)
        return self.stream_cards().count()

    def stream_card(self, index: int = None):
        """The `index`-th stream's card (0-based); None = the newest."""
        cards = self.stream_cards()
        count = cards.count()
        if count == 0:
            raise AssertionError("This testbed has no stream")
        i = count - 1 if index is None else index
        if not 0 <= i < count:
            raise IndexError(f"stream {i}: this testbed has {count} stream(s)")
        return cards.nth(i)

    def stream_name(self, index: int = None):
        """A stream's name field."""
        return self.stream_card(index).get_by_role("textbox", name="Stream name", exact=True)

    def add_stream_button(self):
        return self.main.get_by_role("button", name="Add Stream", exact=True).first

    def add_stream(self, protocol: str, name: str = None) -> None:
        """Add a stream: HTTP, HTTPS, FTP, SMTP or QUIC, named
        "<PROTOCOL>-01" (-02, ...) unless `name` is given. It becomes the
        newest stream (index None)."""
        if protocol not in PROTOCOLS:
            raise ValueError(f"Session Strike stream {protocol!r}: use one of {PROTOCOLS}")
        self.open_step(2)
        before = self.stream_cards().count()
        self.add_stream_button().click()
        dialog = self.page.get_by_role("dialog").filter(has_text="Add Streams")
        dialog.get_by_role("radiogroup", name="Protocol").get_by_role(
            "radio", name=re.compile(rf"^{protocol}\s")
        ).click()
        dialog.get_by_role("button", name="Add stream", exact=True).click()
        expect(dialog).to_have_count(0)
        expect(self.stream_cards()).to_have_count(before + 1)
        if name:
            field = self.stream_name()
            field.fill(name)
            field.press("Tab")
            expect(field).to_have_value(name)

    def stream_protocol(self, index: int = None) -> str:
        """A stream's protocol, from the chip beside its name ("HTTP
        HTTP/1.1", "QUIC")."""
        self.open_step(2)
        chip = self.stream_card(index).get_by_role(
            "button", name=re.compile(rf"^({'|'.join(PROTOCOLS)})(\s|$)")
        ).first
        return chip.inner_text().split()[0]

    def remove_stream(self, index: int = None) -> None:
        self.open_step(2)
        before = self.stream_cards().count()
        self.stream_card(index).get_by_role("button", name=re.compile(r"^Remove ")).click()
        expect(self.stream_cards()).to_have_count(before - 1)

    def route(self, index: int = None) -> str:
        """A stream's route as the editor shows it, e.g. "P1 client ▸ P2
        server", "P1 client ▸ external", "P1 server"."""
        self.open_step(2)
        end = self.stream_card(index).get_by_text(re.compile(r"^P\d+ (client|server)$")).first
        return " ".join(end.locator("xpath=..").inner_text().split())

    def field(self, option: str, index: int = None):
        """The control behind a stream option (see STREAM_OPTIONS) in the
        `index`-th stream's card."""
        option = _ALIASES.get(option, option)
        card = self.stream_card(index)
        if option in _CHECKBOXES:
            return card.get_by_role("checkbox", name=_CHECKBOXES[option], exact=True)
        if option in _SELECTS:
            return card.get_by_role("combobox", name=_SELECTS[option], exact=True)
        name = _TEXT_FIELDS.get(option)
        if name is None:
            raise ValueError(f"Stream option {option!r}: use one of {sorted(STREAM_OPTIONS)}")
        if isinstance(name, str):
            return card.get_by_role("textbox", name=name, exact=True)
        return card.get_by_role("textbox", name=name)

    def configure_stream(self, options: dict, index: int = None) -> None:
        """Set a stream's fields from `options`, e.g.

            {"connections": 10, "file_size": 1500, "method": "GET", "path": "/index.html"}

        Keys are STREAM_OPTIONS ("concurrent" is accepted for
        "connections"). Which exist depends on the protocol and the ports:
        "target_ip" needs a Client port alone, "certificate" / "key" are
        HTTPS, "user" / "password" FTP, "ehlo" / "mail_from" / "rcpt_to" /
        "hostname" SMTP, "requests_per_connection" and "http_version"
        HTTP(S), "method" HTTP(S) and FTP. A "file_size" without
        "size_unit" is in bytes, as the older editor's default was (5.0.34
        defaults the unit to GB). A key the stream has no field for raises
        ValueError before any field is touched."""
        options = {_ALIASES.get(k, k): v for k, v in dict(options or {}).items()}
        removed = {k: why for k, why in _REMOVED_OPTIONS.items() if k in options}
        if removed:
            raise ValueError(f"Stream options removed in 5.0.34: {removed}")
        unknown = sorted(set(options) - set(STREAM_OPTIONS))
        if unknown:
            raise ValueError(f"Stream options {unknown}: use {sorted(STREAM_OPTIONS)}")
        if "file_size" in options:
            # Unit first, always: changing the unit converts the number shown
            # (1500 with GB, then B, becomes 1500000000000).
            unit = options.pop("size_unit", "B")
            options = {"size_unit": unit, **options}
        self.open_step(2)
        missing = [k for k in options if self.field(k, index).count() != 1]
        if missing:
            raise ValueError(
                f"Stream options {missing}: the {self.stream_protocol(index)} stream "
                f"({self.route(index)!r}) has no such field"
            )
        for option, value in options.items():
            self._set(option, value, index)

    def _set(self, option: str, value, index) -> None:
        control = self.field(option, index)
        if option in _CHECKBOXES:
            if control.is_checked() != bool(value):
                control.locator("xpath=..").click()
            expect(control).to_be_checked(checked=bool(value))
        elif option in _SELECTS:
            allowed = [o.strip() for o in control.locator("option").all_inner_texts()]
            if str(value) not in allowed:
                raise ValueError(f"Stream option {option}={value!r}: this stream offers {allowed}")
            control.select_option(label=str(value))
            expect(control.locator("option:checked")).to_have_text(str(value))
        else:
            text = number_text(value) if isinstance(value, (int, float)) else str(value)
            control.fill(text)
            control.press("Tab")
            expect(control).to_have_value(text)
            if control.get_attribute("aria-invalid") == "true":
                raise ValueError(f"Stream option {option}={value!r}: the editor marks it invalid")

    # --- 3 Traffic and Load Profile -------------------------------------
    def duration_checkbox(self):
        return self.main.get_by_role("checkbox", name="Set duration", exact=True)

    def run_length_field(self):
        return self.main.get_by_role("textbox", name="Run length amount", exact=True)

    def set_duration(self, seconds: int) -> None:
        """Run for `seconds`, then stop on its own ("Set duration" on)."""
        self.open_step(3)
        box = self.duration_checkbox()
        if not box.is_checked():
            box.locator("xpath=..").click()
        expect(box).to_be_checked()
        self.main.get_by_role("combobox", name="Run length unit", exact=True).select_option("s")
        field = self.run_length_field()
        field.fill(str(int(seconds)))
        field.press("Tab")
        expect(field).to_have_value(str(int(seconds)))

    def set_until_stopped(self) -> None:
        """Run until someone presses Stop ("Set duration" off)."""
        self.open_step(3)
        box = self.duration_checkbox()
        if box.is_checked():
            box.locator("xpath=..").click()
        expect(box).not_to_be_checked()

    def set_connection_sampling(self, on: bool = True) -> None:
        """Per-connection stats sampled on the datapath (on by default)."""
        self.open_step(3)
        box = self.main.get_by_role("checkbox", name="Connection sampling", exact=True)
        if box.is_checked() != on:
            box.locator("xpath=..").click()
        expect(box).to_be_checked(checked=on)

    # "Test Evaluation" (new in 5.0.34): a run is pass when every rule that
    # is on holds. A new testbed has rule 1, Connection errors, client side,
    # at most 1 %, off.
    def set_rule(self, number: int = 1, on: bool = True, metric: str = None, side: str = None,
                 op: str = None, value=None) -> None:
        """Rule `number`: on/off, its metric (RULE_METRICS), the side it
        applies to ("client" / "server"), "at most" / "at least" and its
        limit. Unset arguments keep what the rule has. The unit follows the
        metric (% for errors, conn/s for the rate)."""
        if metric is not None and metric not in RULE_METRICS:
            raise ValueError(f"Rule metric {metric!r}: use one of {RULE_METRICS}")
        if side is not None and side not in RULE_SIDES:
            raise ValueError(f"Rule side {side!r}: use one of {tuple(RULE_SIDES)}")
        if op is not None and op not in RULE_OPS:
            raise ValueError(f"Rule op {op!r}: use one of {RULE_OPS}")
        self.open_step(3)
        rule = f"Rule {number}"
        box = self.main.get_by_role("checkbox", name=f"{rule} on", exact=True)
        if box.is_checked() != on:
            box.locator("xpath=..").click()
        expect(box).to_be_checked(checked=on)
        if metric is not None:
            select = self.main.get_by_role("combobox", name=f"{rule}: value", exact=True)
            select.select_option(label=metric)
            expect(select.locator("option:checked")).to_have_text(metric)
        if side is not None:
            select = self.main.get_by_role("combobox", name=f"{rule}: applies to", exact=True)
            select.select_option(label=RULE_SIDES[side])
            expect(select.locator("option:checked")).to_have_text(RULE_SIDES[side])
        if op is not None:
            button = self.main.get_by_role("group", name=f"{rule}: limit").get_by_role(
                "button", name=op, exact=True
            )
            button.click()
            expect(button).to_have_attribute("aria-pressed", "true")
        if value is not None:
            field = self.main.get_by_role("textbox", name=f"{rule}: limit value", exact=True)
            text = number_text(value)
            field.fill(text)
            field.press("Tab")
            expect(field).to_have_value(text)
