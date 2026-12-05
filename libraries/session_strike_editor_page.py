"""The Session Strike config editor (NTG 5.0.16): 1 Network & Port
Configuration, 2 Streams, 3 Traffic and Load Profile, and the bottom bar it
shares with the Traffic Engine editor (EditorBar: Save, Start).

A Session Strike testbed uses one or two ports. Each has a role: the Client
opens connections, the Server answers them. With one Client port alone the
stream's "Target IP" names an external server; with one Server port alone
it only listens. A testbed has a single stream (one L7 protocol): once it
exists, "Add Stream" is disabled until it is removed.
"""
import re

from playwright.sync_api import expect

from libraries.base_page import number_text, port_label
from libraries.testbed_editor_page import EditorBar

PROTOCOLS = ("HTTP", "HTTPS", "FTP", "SMTP", "QUIC")
ROLES = ("Client", "Server")
METHODS = {"HTTP": ("GET", "POST", "PUT", "DELETE", "HEAD"),
           "HTTPS": ("GET", "POST", "PUT", "DELETE", "HEAD"),
           "FTP": ("STOR", "RETR")}
SIZE_UNITS = ("B", "KB", "MB", "GB")

# stream option -> (role, accessible name). A compiled pattern where the name
# carries the current unit ("File size B", "Think ms").
_TEXT_FIELDS = {
    "target_ip": "Target IP",          # one Client port alone: the external server
    "concurrent": "Concurrent",
    "max_requests": "Max req",         # 0 = no limit
    "file_size": re.compile(r"^File size\b"),
    "path": "Path",                    # HTTP, HTTPS, FTP
    "certificate": "Certificate",      # HTTPS
    "key": "Key",                      # HTTPS
    "user": "FTP user",                # FTP
    "password": "FTP pass",            # FTP
    "ehlo": "EHLO",                    # SMTP
    "mail_from": "MAIL FROM",          # SMTP
    "rcpt_to": "RCPT TO",              # SMTP
    "hostname": "Hostname",            # SMTP
}
# Shown only with the editor's Advanced switch on.
_ADVANCED_TEXT_FIELDS = {
    "port": "Port",                    # destination port; empty = the protocol's default
    "vhosts": "V-Hosts",
    "think_ms": re.compile(r"^Think\b"),
    "ramp_ms": re.compile(r"^Ramp\b"),     # not on QUIC
    "delay_ms": re.compile(r"^Delay\b"),
}
_CHECKBOXES = {"randomize": "Randomize", "keep_alive": "Keep-alive", "tls": "TLS"}
STREAM_OPTIONS = tuple(_TEXT_FIELDS) + tuple(_ADVANCED_TEXT_FIELDS) + tuple(_CHECKBOXES) + (
    "method", "size_unit",
)


class SessionStrikeEditorPage(EditorBar):
    __test__ = False  # not a pytest test class

    STEP_TITLES = {1: "Network & Port Configuration", 2: "Streams", 3: "Traffic and Load Profile"}

    def __init__(self, page):
        super().__init__(page)
        self.main = page.get_by_role("main")
        self.advanced_switch = page.get_by_role("switch", name="Advanced", exact=True)

    def set_advanced(self, on: bool = True) -> bool:
        """The editor-wide Advanced switch (more stream fields); returns
        whether it was on before."""
        was_on = self.advanced_switch.is_checked()
        if was_on != on:
            self.advanced_switch.click()
        expect(self.advanced_switch).to_be_checked(checked=on)
        return was_on

    # --- 1 Network & Port Configuration --------------------------------
    # A row per port: checkbox "Add Port N" (off) / "Remove Port N" (on),
    # a "Port N role" group (Client / Server), "Port N IP address",
    # "Port N prefix length" (/25-/32) and a gateway field.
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

    def set_port_address(self, port, ip: str, cidr, gateway_ip: str = None) -> None:
        """The port's IP + /cidr (25-32 in this editor), and optionally its
        gateway (the next hop for a server off its subnet)."""
        prefix = str(cidr).lstrip("/")
        if not 25 <= int(prefix) <= 32:
            raise ValueError(f"{port_label(port)} /{prefix}: Session Strike prefixes are /25 to /32")
        self.open_step(1)
        label = port_label(port)
        src = self.page.get_by_role("textbox", name=f"{label} IP address", exact=True)
        src.fill(ip)
        src.press("Tab")
        expect(src).to_have_value(ip)
        select = self.page.get_by_role("combobox", name=f"{label} prefix length", exact=True)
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

    # --- 2 Streams ------------------------------------------------------
    def stream_name(self):
        """The stream's name field; count 0 while the testbed has no stream."""
        return self.main.get_by_role("textbox", name="Stream name", exact=True)

    def add_stream_button(self):
        return self.main.get_by_role("button", name="Add Stream", exact=True)

    def add_stream(self, protocol: str, name: str = None) -> None:
        """Add the testbed's stream: HTTP, HTTPS, FTP, SMTP or QUIC, named
        "<PROTOCOL>-01" unless `name` is given."""
        if protocol not in PROTOCOLS:
            raise ValueError(f"Session Strike stream {protocol!r}: use one of {PROTOCOLS}")
        self.open_step(2)
        if self.stream_name().count():
            raise AssertionError(
                f"This testbed already has a stream ({self.stream_name().input_value()!r}); "
                "Session Strike runs one stream per testbed. remove_stream() first."
            )
        self.add_stream_button().click()
        dialog = self.page.get_by_role("dialog").filter(has_text="Add Streams")
        dialog.get_by_role("radiogroup", name="Protocol").get_by_role(
            "radio", name=re.compile(rf"^{protocol} ")
        ).click()
        dialog.get_by_role("button", name="Add stream", exact=True).click()
        expect(dialog).to_have_count(0)
        expect(self.stream_name()).to_have_count(1)
        if name:
            self.stream_name().fill(name)
            self.stream_name().press("Tab")
            expect(self.stream_name()).to_have_value(name)

    def stream_protocol(self) -> str:
        """The stream's protocol, from its Remove button ("Remove HTTP-01"
        names the stream, so read the protocol chip beside the name)."""
        self.open_step(2)
        for protocol in PROTOCOLS:
            if self.main.get_by_role("button", name=protocol, exact=True).count():
                return protocol
        raise AssertionError("This testbed has no stream")

    def remove_stream(self) -> None:
        self.open_step(2)
        self.main.get_by_role("button", name=re.compile(r"^Remove ")).click()
        expect(self.stream_name()).to_have_count(0)
        expect(self.add_stream_button()).to_be_enabled()

    def route(self) -> str:
        """The stream's one-line route as the editor shows it, e.g.
        "P1 client ▸ P2 server", "P1 client ▸ external", "P1 server"."""
        self.open_step(2)
        # The two ends are separate elements ("P1 client", "▸ P2 server"):
        # read the line that holds them.
        end = self.main.get_by_text(re.compile(r"^P\d+ (client|server)$")).first
        return " ".join(end.locator("xpath=..").inner_text().split())

    def field(self, option: str):
        """The control behind a stream option (see STREAM_OPTIONS)."""
        if option in _CHECKBOXES:
            return self.main.get_by_role("checkbox", name=_CHECKBOXES[option], exact=True)
        if option == "method":
            return self.main.get_by_role("combobox", name="Method", exact=True)
        if option == "size_unit":
            return self.main.get_by_role("combobox", name="Size unit", exact=True)
        name = {**_TEXT_FIELDS, **_ADVANCED_TEXT_FIELDS}.get(option)
        if name is None:
            raise ValueError(f"Stream option {option!r}: use one of {sorted(STREAM_OPTIONS)}")
        if isinstance(name, str):
            return self.main.get_by_role("textbox", name=name, exact=True)
        return self.main.get_by_role("textbox", name=name)

    def configure_stream(self, options: dict) -> None:
        """Set the stream's fields from `options`, e.g.

            {"concurrent": 10, "file_size": 1500, "method": "GET", "path": "/index.html"}

        Keys are STREAM_OPTIONS. Which exist depends on the protocol and
        the ports: "target_ip" needs a Client port alone, "certificate" /
        "key" / "tls" are HTTPS, "user" / "password" FTP, "ehlo" /
        "mail_from" / "rcpt_to" / "hostname" SMTP, "keep_alive" HTTP(S).
        "port", "vhosts", "think_ms", "ramp_ms" and "delay_ms" are behind
        the Advanced switch, which this turns on for them and puts back.
        A key the stream has no field for raises ValueError before any
        other field is touched."""
        options = dict(options or {})
        unknown = sorted(set(options) - set(STREAM_OPTIONS))
        if unknown:
            raise ValueError(f"Stream options {unknown}: use {sorted(STREAM_OPTIONS)}")
        self.open_step(2)
        expect(self.stream_name()).to_have_count(1)
        was_advanced = self.set_advanced(True) if set(options) & set(_ADVANCED_TEXT_FIELDS) else None
        try:
            missing = [k for k in options if self.field(k).count() != 1]
            if missing:
                raise ValueError(
                    f"Stream options {missing}: the {self.stream_protocol()} stream "
                    f"({self.route()!r}) has no such field"
                )
            for option, value in options.items():
                self._set(option, value)
        finally:
            if was_advanced is False:
                self.set_advanced(False)

    def _set(self, option: str, value) -> None:
        control = self.field(option)
        if option in _CHECKBOXES:
            if control.is_checked() != bool(value):
                control.locator("xpath=..").click()
            expect(control).to_be_checked(checked=bool(value))
        elif option in ("method", "size_unit"):
            allowed = [o.strip() for o in control.locator("option").all_inner_texts()]
            if str(value) not in allowed:
                raise ValueError(f"Stream option {option}={value!r}: this stream offers {allowed}")
            control.select_option(str(value))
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
