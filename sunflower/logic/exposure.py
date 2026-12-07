"""Turn a day of badge samples into a sunlight summary and a flower mood."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

from .. import config as C

HAPPY, OKAY, DROOPY, TOO_MUCH = "happy", "okay", "droopy", "too_much"


def sun_weight(lux: float) -> float:
    """How much one minute in this light counts: 0 below BRIGHT_LUX (indoors), then in
    proportion up to a full minute at SUN_FULL_LUX and above. The same rule everywhere
    (flower, web page, badge, bridge)."""
    if lux < C.BRIGHT_LUX:
        return 0.0
    return min(1.0, lux / C.SUN_FULL_LUX)


@dataclass
class Sample:
    t: float    # Unix epoch seconds
    lux: float
    uvi: float


@dataclass
class DaySummary:
    samples: int
    bright_minutes: float
    morning_bright_minutes: float
    uv_dose_sed: float       # standard erythema doses (1 SED = 100 J/m²)
    vitd_iu: float           # rough estimate
    max_uvi: float
    score: float             # 0..1, how well the flower was "fed"
    state: str               # HAPPY / OKAY / DROOPY / TOO_MUCH
    target_min: float = C.BRIGHT_TARGET_MIN   # the day's goal: the user's promise, else the default

    def to_dict(self) -> dict:
        return asdict(self)


def summarize(samples: list[Sample], target_min: float | None = None) -> DaySummary:
    """target_min: minutes of bright light that count as a full "light" score (the morning promise)."""
    target = float(target_min or C.BRIGHT_TARGET_MIN)
    samples = sorted(samples, key=lambda s: s.t)
    bright_s = morning_bright_s = 0.0
    dose_j = 0.0
    for i, s in enumerate(samples):
        # Each sample stands for the time until the next one (capped across gaps).
        if i + 1 < len(samples):
            dt = min(samples[i + 1].t - s.t, C.SAMPLE_GAP_CAP_S)
        else:
            dt = 60.0
        w = sun_weight(s.lux)                # sun minutes: weighted by how strong the light was
        if w:
            bright_s += dt * w
            if datetime.fromtimestamp(s.t).hour < 12:
                morning_bright_s += dt * w
        dose_j += max(s.uvi, 0.0) * C.UVI_TO_W_M2 * dt

    vitd = dose_j / C.MED_J_M2 * C.EXPOSED_SKIN_FRACTION * C.FULL_BODY_MED_IU
    bright_min = bright_s / 60
    light_part = min(1.0, bright_min / target)
    vitd_part = min(1.0, vitd / C.VITD_TARGET_IU)
    score = C.LIGHT_WEIGHT * light_part + C.VITD_WEIGHT * vitd_part
    sed = dose_j / 100

    if sed >= C.SUNBURN_WARN_SED:
        state = TOO_MUCH
    elif score >= C.HAPPY_SCORE:
        state = HAPPY
    elif score >= C.DROOP_SCORE:
        state = OKAY
    else:
        state = DROOPY

    return DaySummary(
        samples=len(samples),
        bright_minutes=round(bright_min, 1),
        morning_bright_minutes=round(morning_bright_s / 60, 1),
        uv_dose_sed=round(sed, 3),
        vitd_iu=round(vitd),
        max_uvi=round(max((s.uvi for s in samples), default=0.0), 2),
        score=round(score, 3),
        state=state,
        target_min=target,
    )
