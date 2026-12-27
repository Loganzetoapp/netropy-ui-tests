"""Reading a column of the Statistics page's Port/Stream tables (NTG 5.0.35).

The header layout is the 5.0.35 Port Statistics table as the saved-run page
showed it on 2026-12-24 (T15 baseline run): a group row whose "Port" cell
spans both header rows, then one row of per-column headers.
"""
import pytest

from libraries.stats_table import cell_at, parse_stat, stat_column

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


# The same table while a run is live (2026-12-26): one-second figures, then
# the run's totals. "Port" is a cell of its own in both header rows.
LIVE_HEADERS = [
    [("Port", 2, 1), ("Current (Last 1 s)", 6, 1), ("Totals", 4, 1), ("Latency", 3, 1), ("Jitter", 2, 1)],
    [("Port ▲ ▼", 1, 1), ("Capture", 1, 1), ("Tx Rate ▲ ▼ Gbps", 1, 1), ("Rx Rate ▲ ▼ Gbps", 1, 1),
     ("Tx ▲ ▼ pps", 1, 1), ("Rx ▲ ▼ pps", 1, 1), ("Latency ▲ ▼ µs", 1, 1), ("Jitter ▲ ▼ µs", 1, 1),
     ("Frame Loss ▲ ▼ %", 1, 1), ("Dropped ▲ ▼ Frames", 1, 1), ("Tx ▲ ▼ Frames", 1, 1), ("Rx ▲ ▼ Frames", 1, 1),
     ("Avg ▲ ▼ µs", 1, 1), ("Min ▲ ▼ µs", 1, 1), ("Max ▲ ▼ µs", 1, 1), ("Avg ▲ ▼ µs", 1, 1), ("Max ▲ ▼ µs", 1, 1)],
]


def test_live_rates_are_the_one_second_figures_not_the_totals():
    assert stat_column(LIVE_HEADERS, "Current (Last 1 s)", "Tx Rate") == (2, "Gbps")
    assert stat_column(LIVE_HEADERS, "Current (Last 1 s)", "Rx Rate") == (3, "Gbps")
    assert stat_column(LIVE_HEADERS, "Totals", "Rx") == (11, "Frames")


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


# The same headers as the page's DOM text gives them: label, then the
# aria-hidden sort arrows, then the unit, with no spaces in between.
RAW_SUB_HEADERS = [[(text.replace(" ▲ ▼ ", "▲▼"), c, r) for text, c, r in row]
                   for row in PORT_TABLE_HEADERS]


def test_headers_without_spaces_around_the_arrows():
    assert RAW_SUB_HEADERS[1][11][0] == "Avg▲▼µs"
    assert stat_column(RAW_SUB_HEADERS, "Latency", "Avg") == (12, "µs")


def test_a_missing_stat_lists_the_groups_columns():
    with pytest.raises(LookupError, match=r"Latency.*columns: Avg µs, Min µs, Max µs"):
        stat_column(PORT_TABLE_HEADERS, "Latency", "Mean")


def test_cell_at_counts_spanned_columns():
    cells = [("Port 1", 1), ("904.6K", 1), ("merged", 2), ("21.401", 1)]
    assert cell_at(cells, 4) == "21.401"
    assert cell_at(cells, 3) == "merged"
    with pytest.raises(LookupError, match="5 columns"):
        cell_at(cells, 5)


def test_parse_us_spelled_without_the_micro_sign():
    assert parse_stat("21.401", "us") == (21.401, 0.001)
