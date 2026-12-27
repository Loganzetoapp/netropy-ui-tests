"""Closing every toast on screen. Each one closed leaves the page at once,
so the rest move up a place: walking them by position skips every other one,
and a long "Activating ... failed" toast left up covers "← Dashboard"
(5.0.35, 2026-12-26)."""
import pytest

from libraries.base_page import BasePage


class FakeToasts:
    """`.toast button` on a page: closing one removes it from the list."""

    def __init__(self, names, stuck=()):
        self.open, self.stuck = list(names), set(stuck)

    def locator(self, selector):
        assert selector == ".toast button"
        return _Closers(self)


class _Closers:
    def __init__(self, page, index=0):
        self._page, self._index = page, index

    def count(self):
        return len(self._page.open)

    @property
    def first(self):
        return _Closers(self._page, 0)

    def nth(self, index):
        return _Closers(self._page, index)

    def all(self):
        return [_Closers(self._page, i) for i in range(self.count())]

    def click(self, timeout=None):
        toasts = self._page.open
        if self._index >= len(toasts) or toasts[self._index] in self._page.stuck:
            raise TimeoutError("nothing to click")
        del toasts[self._index]


@pytest.mark.parametrize("n", [0, 1, 2, 4, 5])
def test_every_toast_is_closed(n):
    page = FakeToasts([f"toast {i}" for i in range(n)])
    BasePage(page).dismiss_toasts()
    assert page.open == []


def test_a_toast_that_will_not_close_does_not_hang_or_raise():
    page = FakeToasts(["fading"], stuck=["fading"])
    BasePage(page).dismiss_toasts()
    assert page.open == ["fading"]
