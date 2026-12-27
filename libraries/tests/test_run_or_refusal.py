"""TrafficEngine.run_or_refusal(): a config the unit may refuse gives either a
run or the reason, and only a refusal of the config counts as one."""
import pytest

from libraries import StreamSpec, TestbedSpec
from libraries.traffic_engine import TrafficEngine

SPEC = TestbedSpec(ports={}, streams=[StreamSpec("TCP")], frame_size=64, duration_s=5)
VALIDATION = ('Activating "T14" failed: config validation failed: streams[stream_id=1]: frame_template: '
              'headers total 54 bytes ... raise frame_size.min to at least 74')
OTHER = 'Activating "T14" failed: ntg_portd RELEASE_PORTS: Invalid argument'


class Editor:
    def __init__(self, answer):
        self.answer = answer

    def try_start(self):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class Health:
    def diagnose_failed_start(self, name, error):
        raise AssertionError(f"diagnosed {name}: {error}") from error


def _engine(create_error=None, start=None):
    engine = TrafficEngine.__new__(TrafficEngine)
    engine.editor, engine.health = Editor(start), Health()

    def create(name, spec):
        if create_error:
            raise create_error

    engine.create = create
    engine.wait = lambda name, spec, label="main": f"run of {name} ({label})"
    return engine


def test_an_accepted_config_gives_its_run():
    assert _engine().run_or_refusal("T14", SPEC, label="tcp") == ("run of T14 (tcp)", None)


def test_a_value_the_editor_rejects_is_a_refusal():
    engine = _engine(create_error=ValueError("stream 1: the editor rejects frame size 64"))
    assert engine.run_or_refusal("T14", SPEC) == (None, "stream 1: the editor rejects frame size 64")


def test_a_config_activation_rejects_is_a_refusal():
    assert _engine(start=VALIDATION).run_or_refusal("T14", SPEC) == (None, VALIDATION)


@pytest.mark.parametrize("start", [OTHER, AssertionError("Traffic never started")])
def test_any_other_failed_start_is_diagnosed(start):
    with pytest.raises(AssertionError, match="diagnosed T14: "):
        _engine(start=start).run_or_refusal("T14", SPEC)


def test_a_failure_while_building_is_not_a_refusal():
    with pytest.raises(AssertionError, match="no such row"):
        _engine(create_error=AssertionError("no such row")).run_or_refusal("T14", SPEC)
