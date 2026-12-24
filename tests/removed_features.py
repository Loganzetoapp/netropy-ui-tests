"""Skip markers for tests whose feature the product removed, in one place.

5.0.14 rebuilt the testbed editor; some controls these tests exercised no
longer exist. The tests stay (skipped, with the reason) until the test plan
says whether to retire them or re-target them at the new UI. Don't use this
for a control that moved or was renamed: port the test instead."""
import pytest


def removed_in_5014(what: str):
    return pytest.mark.skip(reason=f"Removed in NTG 5.0.14 (editor redesign): {what}. "
                                   "Pending a test-plan decision (retire or re-target).")
