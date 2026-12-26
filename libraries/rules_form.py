"""The pass/fail rule list ("Test Evaluation", NTG 5.0.34+).

The same widget sits in the Session Strike editor's step 3 and, from
5.0.35, in a saved run's "Rules of run N" dialog (it replaced the run's
"Pass criteria" popover). A run is pass when every rule that is on holds.
Each rule is a row of controls named after its number:

    "Rule N on" (switch)     "Rule N: value" (the metric)
    "Rule N: applies to"     "Rule N: limit" (at most / at least buttons)
    "Rule N: limit value"    "Rule N: unit"

The Controller stores the list as `{"rule": [{id, metric, scope, op,
value, unit, enabled}], "result": [...]}` (in a testbed's `evaluation`,
and in a saved run's `criteria`), with keys rather than the labels shown:
metric "frame-loss", scope "test", op "at-most", unit "percent".
"""
import re
from typing import Optional

from playwright.sync_api import expect

from libraries.base_page import number_text

OPS = ("at most", "at least")
_RULE_SWITCH = re.compile(r"^Rule \d+ on$")


class RulesForm:
    """The rule rows inside `container` (an editor step or a dialog)."""

    def __init__(self, container):
        self.root = container

    def _switch(self, number: int):
        return self.root.get_by_role("checkbox", name=f"Rule {number} on", exact=True)

    def count(self) -> int:
        """How many rules the list has, on or off."""
        return self.root.get_by_role("checkbox", name=_RULE_SWITCH).count()

    def set_rule(self, number: int, on: bool = None, metric: str = None, applies_to: str = None,
                 op: str = None, value=None, unit: str = None) -> None:
        """Rule `number`, by the labels the page shows: its metric ("Frame
        loss"), what it applies to ("Whole test", "Client side"), "at most" /
        "at least", its limit and unit ("%", "ms"). Unset arguments keep what
        the rule has. The metric is set before the unit, whose choices follow it."""
        if op is not None and op not in OPS:
            raise ValueError(f"Rule op {op!r}: use one of {OPS}")
        rule = f"Rule {number}"
        if on is not None:
            box = self._switch(number)
            if box.is_checked() != on:
                box.locator("xpath=..").click()  # a styled switch: the input itself is hidden
            expect(box).to_be_checked(checked=on)
        for name, label in ((f"{rule}: value", metric), (f"{rule}: applies to", applies_to)):
            if label is not None:
                self._select(name, label)
        if op is not None:
            button = self.root.get_by_role("group", name=f"{rule}: limit").get_by_role(
                "button", name=op, exact=True
            )
            button.click()
            expect(button).to_have_attribute("aria-pressed", "true")
        if value is not None:
            field = self.root.get_by_role("textbox", name=f"{rule}: limit value", exact=True)
            text = number_text(value)
            field.fill(text)
            field.press("Tab")
            expect(field).to_have_value(text)
        if unit is not None:
            self._select(f"{rule}: unit", unit)

    def _select(self, name: str, label: str) -> None:
        select = self.root.get_by_role("combobox", name=name, exact=True)
        select.select_option(label=label)
        expect(select.locator("option:checked")).to_have_text(label)


def enabled_rule(criteria: Optional[dict], metric: str, scope: str = "test",
                 unit: str = None) -> Optional[dict]:
    """The first rule that is on for `metric` over `scope` (and `unit`, if
    given) in a stored rule list (a saved run's `criteria`), or None."""
    for rule in (criteria or {}).get("rule") or []:
        if (rule.get("enabled") and rule.get("metric") == metric and rule.get("scope") == scope
                and (unit is None or rule.get("unit") == unit)):
            return rule
    return None
