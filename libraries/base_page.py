from playwright.sync_api import Page


def port_label(port) -> str:
    """3 or "3" or "Port 3" -> "Port 3"."""
    text = str(port)
    return text if text.startswith("Port ") else f"Port {text}"


def port_number(port) -> int:
    """3 or "3" or "Port 3" -> 3."""
    return int(str(port).replace("Port ", ""))


def number_text(value) -> str:
    """A number as a form field shows it: 500.0 -> "500", 0.5 -> "0.5",
    1500000.0 -> "1500000" (never "1.5e+06")."""
    value = float(value)
    return str(int(value)) if value.is_integer() else format(value, "f").rstrip("0").rstrip(".")


class BasePage:
    def __init__(self, page: Page):
        self.page = page

    def toasts(self) -> list:
        """Text of every toast on screen. The app reports most errors only
        as toasts, so failures quote these."""
        return self.page.locator(".toast").all_inner_texts()

    def dismiss_toasts(self) -> None:
        """Close any toasts. They sit over the top-right controls ("←
        Dashboard") for ~5 s, and a click there waits for them to fade."""
        close = self.page.locator(".toast button")
        # Always the first one: a closed toast leaves at once and the rest move up.
        for _ in range(close.count()):
            if not close.count():
                return
            try:
                close.first.click(timeout=1_000)
            except Exception:
                pass  # already faded
