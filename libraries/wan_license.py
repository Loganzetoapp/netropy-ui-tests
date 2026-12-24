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
from typing import Optional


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
