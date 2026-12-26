"""When WAN tests should skip because the emulator's temporary license has
lapsed.

The emulator's API reports no license state (`WanApi.device()` has no such
field). What a lapsed temporary license does show is the "Netropy License
Installation" notice on every page load. So a WAN test skips only when both
hold: today is on or after the expiry date given in `.env`
(`WAN_LICENSE_EXPIRES`), and the notice is still up. Once a key is installed
the notice goes and the tests run again, whatever the date.

Pure: no imports from `libraries`, so it is testable with no browser and no
lab box.
"""
from datetime import date
from typing import Callable, Optional


def parse_date(text: Optional[str]) -> Optional[date]:
    """An ISO `YYYY-MM-DD` date; empty, missing or invalid gives None."""
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return None


def skip_reason(expires: Optional[date], today: date, notice_shown: bool) -> Optional[str]:
    """Why a WAN test should skip, or None when it should run."""
    if expires is None or today < expires or not notice_shown:
        return None
    return (
        f"WAN emulator license expired on {expires:%Y-%m-%d} (its License Installation "
        "notice is still up): install the key; see netropy-ui-findings.md"
    )


def gate(expires: Optional[date], today: date, notice_shown: Callable[[], bool]) -> Optional[str]:
    """What the `wan_page` fixture asks once per WAN test: a skip reason, or
    None to run. Before the date (or with none set) the emulator is not
    checked here, so a failure there raises as usual. From the date on,
    `notice_shown()` signs in and looks for the notice; nobody has seen the
    box after its license lapses, so if that fails in any way the test
    skips with the error, rather than every WAN test erroring each run."""
    if expires is None or today < expires:
        return None
    try:
        shown = notice_shown()
    except Exception as exc:
        lines = str(exc).strip().splitlines()
        first = lines[0] if lines else ""
        return (
            f"WAN emulator unusable after its license date {expires:%Y-%m-%d} "
            f"({type(exc).__name__}: {first}): install the key; see netropy-ui-findings.md"
        )
    return skip_reason(expires, today, shown)
