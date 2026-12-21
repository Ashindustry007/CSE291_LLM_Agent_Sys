"""Synthetic tool time: pad each executed tool call up to a target drawn from U(time - jitter, time + jitter).

Real SWE-bench tool calls in our runs take ~0.3 s, too short for KV pinning policies to matter. The pad is
seeded by (session_id, step, call) so a rerun of the same session draws the same targets. Off unless
SYNTH_TOOL_TIME_S is set to a positive number.
"""

import os
import random

from pydantic import BaseModel, ConfigDict

TIME_ENV = "SYNTH_TOOL_TIME_S"
JITTER_ENV = "SYNTH_TOOL_JITTER_S"


class SynthDelay(BaseModel):
    model_config = ConfigDict(frozen=True)
    time_s: float
    jitter_s: float

    def target_s(self, session_id: str, step: int, call: int) -> float:
        rng = random.Random(f"{session_id}:{step}:{call}")
        return max(0.0, rng.uniform(self.time_s - self.jitter_s, self.time_s + self.jitter_s))

    def pad_s(self, session_id: str, step: int, call: int, real_s: float) -> float:
        """Seconds to sleep so the tool call lasts its target; 0 when the real call already took longer."""
        return max(0.0, self.target_s(session_id, step, call) - real_s)


def synth_delay_from_env(env: dict[str, str] | None = None) -> SynthDelay | None:
    env = os.environ if env is None else env
    time_s = float(env.get(TIME_ENV) or 0)
    jitter_s = float(env.get(JITTER_ENV) or 0)
    if time_s < 0 or jitter_s < 0:
        raise ValueError(f"{TIME_ENV}={time_s} and {JITTER_ENV}={jitter_s} must be >= 0")
    if time_s == 0:
        return None
    return SynthDelay(time_s=time_s, jitter_s=jitter_s)
