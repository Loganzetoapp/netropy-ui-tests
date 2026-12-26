"""T23 — every testbed name the Session Strike files build fits the unit's
limit (settings.MAX_TESTBED_NAME_LEN: a longer name saves but 502s on
activate), no two cases share one, and every protocol has its options and
addresses. Catches a bad case table before a run does.

Hardware-free: only reads the tables.
"""
import pytest

from libraries import settings
from libraries.session_strike_editor_page import PROTOCOLS
from libraries.session_strike_editor_page import STREAM_OPTIONS as KNOWN_OPTIONS
from tests.t23_session_strike import test_t23_ss_single_port as single
from tests.t23_session_strike import test_t23_ss_two_port as two
from tests.t23_session_strike import test_t23_ss_wan as wan
from tests.t23_session_strike.cases import STREAM_OPTIONS, TWO_PORT_NETWORKS, testbed_name


@pytest.mark.hardware_free
def test_t23_ss_testbed_names_fit_and_differ():
    prefixes = [single.PREFIX, two.PREFIX] + [prefix for prefix, _ in wan.PATHS.values()]
    names = [testbed_name(prefix, protocol) for prefix in prefixes for protocol in PROTOCOLS]
    too_long = [n for n in names if len(n) > settings.MAX_TESTBED_NAME_LEN]
    assert not too_long, f"over {settings.MAX_TESTBED_NAME_LEN} characters: {too_long}"
    assert len(set(names)) == len(names)


@pytest.mark.hardware_free
@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_t23_ss_every_protocol_has_a_case(protocol):
    assert set(STREAM_OPTIONS[protocol]) <= set(KNOWN_OPTIONS), STREAM_OPTIONS[protocol]
    assert len(TWO_PORT_NETWORKS[protocol]) == 2
