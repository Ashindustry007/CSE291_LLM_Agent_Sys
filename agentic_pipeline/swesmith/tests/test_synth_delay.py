"""synth_delay.py: targets stay in range, repeat per (session, step, call), and the env switch."""

import pytest

from synth_delay import JITTER_ENV, TIME_ENV, SynthDelay, synth_delay_from_env


def test_short_tool_is_padded_into_the_target_range() -> None:
    synth = SynthDelay(time_s=8.0, jitter_s=2.0)
    for step in range(200):
        pad = synth.pad_s("django__django-1", step, 0, real_s=0.3)
        assert 6.0 - 0.3 <= pad <= 10.0 - 0.3


def test_targets_are_deterministic_and_vary_by_step() -> None:
    a, b = SynthDelay(time_s=8.0, jitter_s=2.0), SynthDelay(time_s=8.0, jitter_s=2.0)
    assert a.target_s("s", 3, 0) == b.target_s("s", 3, 0)
    assert len({a.target_s("s", step, 0) for step in range(20)}) > 1


def test_slow_tool_gets_no_pad() -> None:
    assert SynthDelay(time_s=8.0, jitter_s=2.0).pad_s("s", 1, 0, real_s=12.0) == 0.0


def test_jitter_wider_than_time_never_goes_negative() -> None:
    synth = SynthDelay(time_s=1.0, jitter_s=5.0)
    assert all(synth.target_s("s", step, 0) >= 0.0 for step in range(100))


def test_env_switch() -> None:
    assert synth_delay_from_env({}) is None
    assert synth_delay_from_env({TIME_ENV: "0", JITTER_ENV: "2"}) is None
    assert synth_delay_from_env({TIME_ENV: "8", JITTER_ENV: "2"}) == SynthDelay(time_s=8.0, jitter_s=2.0)
    with pytest.raises(ValueError):
        synth_delay_from_env({TIME_ENV: "-1"})
