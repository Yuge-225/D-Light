"""What the sunflower says: morning plan, reaction on coming home, and one piece of nightly advice."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .. import config as C
from .exposure import DROOPY, HAPPY, OKAY, TOO_MUCH, DaySummary
from .forecast import DayForecast


@dataclass
class Message:
    title: str     # short line for the PiTFT
    body: str      # a few words for the PiTFT
    speech: str    # what the speaker says


def _pick(options: list[str], day: str) -> str:
    """Rotate through variants by date so the advice doesn't repeat every night."""
    return options[date.fromisoformat(day).toordinal() % len(options)]


def morning(f: DayForecast) -> Message:
    t = f.best_time_text()
    if f.uv_useful:
        return Message(
            "Good morning!",
            f"Best sun: {t}\nUV up to {f.max_uvi:.0f}",
            f"Good morning! The sun is strongest around {t} today. "
            f"Fifteen minutes outside then will feed both of us.",
        )
    return Message(
        "Good morning!",
        f"Best light: {t}\nUV only {f.max_uvi:.1f}, {f.temp_at_best:.0f}°C",
        f"Good morning! The sun is weak today, but daylight still helps your mood. "
        f"Try to step outside around {t}, and get some light before sunset at {f.sunset_text()}",
    )


# ---- the morning promise ------------------------------------------------------
def promise_ask(minutes: int) -> Message:
    return Message("Sun promise?", f"{minutes} min today\nturn knob, press",
                   "How many minutes of sunshine will you collect today? "
                   "Turn my knob to choose, then press it to promise.")


def promise_made(minutes: int, badge_docked: bool | None = None) -> Message:
    badge = " Don't forget to take your badge!" if badge_docked is not False else ""
    return Message(f"Promise: {minutes} min", "Take your badge!",
                   f"Promise made: {minutes} minutes of sunshine today.{badge}")


def badge_taken(minutes: int | None) -> Message:
    goal = f" Let's get our {minutes} minutes." if minutes else ""
    return Message("Have a sunny day!", f"Goal: {minutes} min" if minutes else "Wear me outside",
                   f"Badge is with you. Have a sunny day!{goal}")


def promise_line(s: DaySummary, promise: int | None) -> str:
    """One sentence comparing the day with the morning promise ('' if there was none)."""
    if not promise:
        return ""
    got = round(s.bright_minutes)
    if got >= promise:
        return f"You promised {promise} minutes and got {got}. Promise kept! "
    return f"You promised {promise} minutes and got {got} so far. "


def next_promise(s: DaySummary | None, promise: int | None) -> int:
    """A gentle suggestion for tomorrow: a bit more after a kept promise, the same after a missed one."""
    base = promise or C.BRIGHT_TARGET_MIN
    if s is not None and promise and s.bright_minutes >= promise:
        return min(C.PROMISE_MAX_MIN, base + C.PROMISE_STEP_MIN)
    return base


def reaction(s: DaySummary, promise: int | None = None) -> Message:
    msg = _reaction(s)
    if promise:
        msg.body = f"{s.bright_minutes:.0f} / {promise} min promised\n" + msg.body.split("\n", 1)[-1]
        msg.speech = promise_line(s, promise) + msg.speech
    return msg


def _reaction(s: DaySummary) -> Message:
    mins = f"{s.bright_minutes:.0f} min bright light"
    if s.state == TOO_MUCH:
        return Message("Whoa, lots of sun!", f"{mins}\nUV dose {s.uv_dose_sed:.1f} SED",
                       "That was a lot of sun today! Next time, remember sunscreen.")
    if s.state == HAPPY:
        return Message("Yum, sunshine!", f"{mins}\n~{s.vitd_iu:.0f} IU vit D (est.)",
                       "Mmm, thank you! I got plenty of sunshine today.")
    if s.state == OKAY:
        return Message("Not bad", f"{mins}\n~{s.vitd_iu:.0f} IU vit D (est.)",
                       "Thanks, I got a little sun today. A bit more would be nice.")
    return Message("So hungry...", f"only {mins}",
                   "I barely got any sunshine today. I'm feeling a little droopy.")


def needs_doctor(week: list[dict]) -> bool:
    """Too little sun on most days of the last week (from badge data only)."""
    low = sum(1 for r in week if r.get("state") == DROOPY)
    return low >= C.LOW_DAYS_FOR_DOCTOR


def night(s: DaySummary | None, f: DayForecast, week: list[dict], day: str,
          promise: int | None = None) -> Message:
    """Summary of today (vs the promise) + one piece of advice for tomorrow."""
    msg = _night(s, f, week, day)
    if s is not None and promise:
        msg.speech = (promise_line(s, promise).replace(" so far", "") + msg.speech
                      + f" Tomorrow's promise? Maybe {next_promise(s, promise)} minutes.")
    return msg


def _night(s: DaySummary | None, f: DayForecast, week: list[dict], day: str) -> Message:
    t = f.best_time_text()
    if needs_doctor(week):
        return Message(
            "Check in with a doctor?",
            "Very little sun\nmost of this week",
            "We've had very little sunlight on most days this week. "
            "If you've been feeling tired or down, it might be worth asking a doctor "
            "to check your vitamin D. I can only estimate, I can't diagnose.",
        )
    if s is None:
        return Message("Good night", "No badge data today",
                       "I didn't get any badge data today. Don't forget to wear your badge tomorrow!")
    if s.state == TOO_MUCH:
        return Message("Sunscreen tomorrow", "Shade at midday",
                       "You got plenty of sun today. Tomorrow, wear sunscreen and take breaks in the shade.")
    if s.state == DROOPY:
        return Message("Walk at " + t, "20 min outside\ntomorrow",
                       _pick([
                           f"Tomorrow, try a twenty minute walk around {t}. Daylight is good for mood.",
                           f"How about lunch outside tomorrow around {t}? Even cloudy light helps.",
                           "Tomorrow morning, sit by a bright window or step outside soon after you wake up.",
                       ], day))
    if s.state == OKAY:
        return Message("A bit more sun", "eggs, salmon,\nfortified milk",
                       _pick([
                           "Winter sun is weak. Eggs, salmon or fortified milk can help with vitamin D.",
                           f"Try to catch a little more light around {t} tomorrow, and maybe have fish for dinner.",
                           "Mushrooms grown under UV light and fortified cereal also have vitamin D.",
                       ], day))
    return Message("Great day!", "Keep it up",
                   _pick([
                       "Great day! Same time outside tomorrow?",
                       "We both had a good day. Sleep well!",
                   ], day))


def day_label(day: str, today: str) -> str:
    d, t = date.fromisoformat(day), date.fromisoformat(today)
    if d == t:
        return "Today"
    if (t - d).days == 1:
        return "Yesterday"
    return d.strftime("%A")


def review(day: str, today: str, s: DaySummary | None) -> Message:
    """What the flower shows/says while the user scrubs through the week with the knob."""
    label = day_label(day, today)
    short = date.fromisoformat(day).strftime("%a %b %d")
    if s is None:
        return Message(f"{label}", f"{short}\nno badge data",
                       f"{label}, I didn't get any badge data.")
    feeling = {HAPPY: "I was happy", OKAY: "I was okay", DROOPY: "I was hungry for sun",
               TOO_MUCH: "it was almost too much sun"}[s.state]
    return Message(
        f"{label}",
        f"{short}\n{s.bright_minutes:.0f} min bright light\n~{s.vitd_iu:.0f} IU vit D",
        f"{label}, you got {s.bright_minutes:.0f} minutes of bright light, "
        f"and about {s.vitd_iu:.0f} units of vitamin D. {feeling}.",
    )
