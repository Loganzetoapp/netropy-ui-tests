"""Reading a column of the Statistics page's Port/Stream tables (NTG 5.0.35).

The header layout is the 5.0.35 Port Statistics table as the saved-run page
showed it on 2026-12-24 (T15 baseline run): a group row whose "Port" cell
spans both header rows, then one row of per-column headers.
"""
import pytest

from libraries.stats_table import parse_stat, stat_column

PORT_TABLE_HEADERS = [
    [("Port ▲ ▼", 1, 2), ("Totals", 3, 1), ("Tx Rate", 4, 1), ("Rx Rate", 4, 1),
     ("Latency", 3, 1), ("Jitter", 2, 1)],
    [("Tx ▲ ▼ Frames", 1, 1), ("Rx ▲ ▼ Frames", 1, 1), ("Frame Loss ▲ ▼ %", 1, 1),
     ("Avg ▲ ▼ Mbps", 1, 1), ("Min ▲ ▼ Mbps", 1, 1), ("Max ▲ ▼ Mbps", 1, 1), ("Avg ▲ ▼ pps", 1, 1),
     ("Avg ▲ ▼ Mbps", 1, 1), ("Min ▲ ▼ Mbps", 1, 1), ("Max ▲ ▼ Mbps", 1, 1), ("Avg ▲ ▼ pps", 1, 1),
     ("Avg ▲ ▼ µs", 1, 1), ("Min ▲ ▼ µs", 1, 1), ("Max ▲ ▼ µs", 1, 1),
     ("Avg ▲ ▼ µs", 1, 1), ("Max ▲ ▼ µs", 1, 1)],
]
# The Port 1 row of that run: its 13th cell (index 12) is the Avg latency.
PORT_1_ROW = ["Port 1", "904.6K", "904.6K", "0.000%", "440", "2.1", "500", "36,183",
              "440", "2.1", "500", "36,183", "21.401", "9.957", "47.915", "12.422", "36.381"]


def test_latency_avg_column_and_unit():
    col, unit = stat_column(PORT_TABLE_HEADERS, "Latency", "Avg")
    assert (col, unit) == (12, "µs") and PORT_1_ROW[col] == "21.401"


def test_jitter_avg_is_not_confused_with_latency_avg():
    assert stat_column(PORT_TABLE_HEADERS, "Jitter", "Avg") == (15, "µs")


def test_a_hidden_or_renamed_group_says_what_is_there():
    with pytest.raises(LookupError, match="Delay.*Latency"):
        stat_column(PORT_TABLE_HEADERS, "Delay", "Avg")


def test_parse_microseconds_with_its_resolution():
    assert parse_stat("21.401", "µs") == (21.401, 0.001)


def test_parse_milliseconds_into_microseconds():
    value, resolution = parse_stat("1,234.5", "ms")
    assert value == pytest.approx(1_234_500.0) and resolution == pytest.approx(100.0)


def test_parse_whole_number():
    assert parse_stat("36,183", "µs") == (36_183.0, 1.0)


def test_parse_rejects_an_unknown_unit_or_a_blank_cell():
    with pytest.raises(ValueError):
        parse_stat("21.401", "s")
    with pytest.raises(ValueError):
        parse_stat("—", "µs")
