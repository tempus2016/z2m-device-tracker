"""What Shepherd says through Assist: plain sentences built from the app's data, and the match
between a spoken device name and a tracked device.

Plain functions with no Home Assistant imports. Every answer is something a voice can read out:
no markdown, no addresses, whole numbers.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from .answers import battery_answer, device_rows, issue_rows
from .batteries import device_name, network_label
from .const import STATUS_ACTIVE

# How many devices an answer names before it says "and N more".
MAX_NAMED = 4
# How many close names a "which one?" answer offers.
MAX_SUGGESTIONS = 3
BATTERY_DAYS = 30
DROP_OUT_DAYS = 7

INTENT_PROBLEMS = "ShepherdProblems"
INTENT_OFFLINE = "ShepherdOffline"
INTENT_BATTERIES_DUE = "ShepherdBatteriesDue"
INTENT_DEVICE_STATUS = "ShepherdDeviceStatus"
INTENT_NETWORK_SCORE = "ShepherdNetworkScore"
INTENT_BATTERY_REPLACED = "ShepherdBatteryReplaced"

# English sentences for Home Assistant's built-in (non-AI) Assist agent, in its sentence template
# syntax: [optional], (one|of), {device} takes any words. No punctuation but the apostrophe.
SENTENCES: dict[str, list[str]] = {
    INTENT_PROBLEMS: [
        "(which|what) [of my] devices have [a] (problem|problems|issues)",
        "(do|does) any [of my] (device|devices) have [a] (problem|problems|issues)",
        "are there [any] (problems|issues) with my devices",
        "[ask] shepherd [for] [the] (problems|issues)",
        "what does shepherd say",
    ],
    INTENT_OFFLINE: [
        "is (anything|any device) offline",
        "are any [of my] devices offline",
        "(which|what) [of my] devices are offline",
        "(what is|what's|whats) offline",
    ],
    INTENT_BATTERIES_DUE: [
        "(which|what) batteries are due",
        "(which|what) batteries need (changing|replacing|to be changed|to be replaced)",
        "(which|what) batteries (do|should) i [need to] (buy|change|replace)",
        "do i need [to buy] [any] [new] batteries",
    ],
    # "How is the hall door doing" is added by device_status_sentences, with the real names in it.
    INTENT_DEVICE_STATUS: [
        "shepherd (status|report) (of|for|on) [the|my] {device}",
    ],
    INTENT_NETWORK_SCORE: [
        "(what is|what's|whats) (my|the) [zigbee] (network|mesh) score",
        "how healthy is (my|the) [zigbee] (network|mesh)",
    ],
    INTENT_BATTERY_REPLACED: [
        "i [have] [just] (changed|replaced|swapped) the (battery|batteries) (in|of|on|for) [the|my] {device}",
        "i [have] [just] put [a] new (battery|batteries) in [the|my] {device}",
    ],
}

# The app's mesh score weights (z2m_tracker/app/mesh_score.py), to say which part costs most.
SCORE_WEIGHTS = {"online": 40, "lqi": 20, "backup": 20, "problems": 20}

NOT_LOADED = "Shepherd is not loaded."
APP_UNREACHABLE = "The Shepherd app is not reachable right now."
NO_DEVICE_NAME = "Which device? Say its name as Shepherd shows it."
ADMIN_ONLY = "Only an administrator can record a battery change."

_LEADING_WORDS = ("the ", "my ", "our ")
_APOSTROPHES = re.compile("['\u2019]")
_NOT_WORD = re.compile(r"[^\w\s]|_", re.UNICODE)


def normalise(text: Any) -> str:
    """Lower case, punctuation and underscores as spaces, single spaces."""
    return " ".join(_NOT_WORD.sub(" ", str(text or "").casefold()).split())


def _spoken_name(text: Any) -> str:
    name = normalise(text)
    for word in _LEADING_WORDS:
        if name.startswith(word) and len(name) > len(word):
            name = name[len(word) :]
    return name


# "How is X doing" would catch "how is the weather doing" with {device} in it, and a sentence
# can't hand a question back once it has matched. So that one lists the names it answers to.
HOW_IS = "(how is|how's|hows) [the|my]"
MAX_SENTENCE_NAMES = 500
MAX_SENTENCE_NAME_LENGTH = 60
# Everything but letters, digits and spaces could be template syntax: ( ) [ ] { } < > | @ ; \
_NOT_TEMPLATE_SAFE = re.compile(r"[^\w\s\x00]|_", re.UNICODE)
_INNER_APOSTROPHE = re.compile(r"(?<=[^\W_])'(?=[^\W_])", re.UNICODE)
_HOW_IS_QUESTION = re.compile(r"how(?: is| s|s) (?:(?:the|my) )?(.+) doing")


def sentence_names(name: Any) -> set[str]:
    """A device name as plain words for a sentence template: lower case, letters and digits
    only, anything else a space. "Dad's lamp" gives two, with the apostrophe and without, as
    either may be typed; an apostrophe inside a word is no template syntax. Empty when nothing
    is left or the name is too long to say."""
    text = str(name or "").lower().replace("\u2019", "'").replace("\x00", " ")
    # Mark the apostrophes inside words, then drop the rest with the other punctuation.
    kept = _INNER_APOSTROPHE.sub("\x00", text).replace("'", " ")
    out = set()
    for apostrophe in ("'", ""):
        words = " ".join(_NOT_TEMPLATE_SAFE.sub(" ", kept).replace("\x00", apostrophe).split())
        if words and len(words) <= MAX_SENTENCE_NAME_LENGTH:
            out.add(words)
    return out


def device_status_sentences(data: dict) -> list[str]:
    """The built-in agent's sentences for one device's status: "Shepherd status of" takes any
    words, "how is ... doing" only the names of the devices on a network now."""
    sentences = list(SENTENCES[INTENT_DEVICE_STATUS])
    names: set[str] = set()
    for record in (data.get("devices") or {}).values():
        if _tracked(record):
            for key in ("friendly_name", "ha_name"):
                names |= sentence_names(record.get(key))
    listed = sorted(names)[:MAX_SENTENCE_NAMES]
    if listed:
        sentences.insert(0, f"{HOW_IS} ({'|'.join(listed)}) doing")
    return sentences


def device_from_question(text: Any) -> str:
    """The device named in "How is the hall door doing?". Empty for any other text."""
    match = _HOW_IS_QUESTION.fullmatch(normalise(text))
    return match.group(1) if match else ""


@dataclass
class DeviceMatch:
    """The device a spoken name means. `ieee` is None when none or several fit; `suggestions`
    then holds up to three names to offer."""

    spoken: str
    ieee: str | None = None
    name: str = ""
    ambiguous: bool = False
    suggestions: list[str] = field(default_factory=list)


def _tracked(record: dict) -> bool:
    # On a network now, and not the coordinator or a device from a network no longer listened to.
    return record.get("type") != "Coordinator" and not record.get("frozen") and record.get("status") == STATUS_ACTIVE


def _candidates(data: dict) -> list[tuple[str, str, set[str]]]:
    """(ieee, name shown, normalised names) of each device still on a network."""
    out = []
    for ieee, record in (data.get("devices") or {}).items():
        if not _tracked(record):
            continue
        names = {normalise(record.get(key)) for key in ("friendly_name", "ha_name")}
        # "Dads lamp" as well as "Dad's lamp".
        names |= {normalise(_APOSTROPHES.sub("", str(record.get(key) or ""))) for key in ("friendly_name", "ha_name")}
        names -= {""}
        if names:
            out.append((ieee, device_name(record), names))
    return out


def _shortlist(names: list[str]) -> list[str]:
    return sorted(set(names), key=str.lower)[:MAX_SUGGESTIONS]


def match_device(data: dict, spoken: Any) -> DeviceMatch:
    """Find the device called `spoken`: the exact name first, then the only device whose name
    contains it, then the only one with all its words. Case and punctuation don't count."""
    wanted = _spoken_name(spoken)
    result = DeviceMatch(spoken=str(spoken or "").strip())
    if not wanted:
        return result
    candidates = _candidates(data)
    words = set(wanted.split())
    tests = (
        lambda names: wanted in names,
        lambda names: any(wanted in name for name in names),
        lambda names: any(words <= set(name.split()) for name in names),
    )
    for test in tests:
        hits = [(ieee, name) for ieee, name, names in candidates if test(names)]
        if len(hits) == 1:
            result.ieee, result.name = hits[0]
            return result
        if hits:
            result.ambiguous = True
            result.suggestions = _shortlist([name for _ieee, name in hits])
            return result
    by_norm = {norm: name for _ieee, name, names in candidates for norm in names}
    close = difflib.get_close_matches(wanted, list(by_norm), n=MAX_SUGGESTIONS, cutoff=0.6)
    shared = [norm for norm in by_norm if words & set(norm.split())]
    seen: list[str] = []
    for norm in [*close, *sorted(shared)]:
        if by_norm[norm] not in seen:
            seen.append(by_norm[norm])
    result.suggestions = seen[:MAX_SUGGESTIONS]
    return result


def join_names(items: list[str], last: str = "and") -> str:
    """ "A", "A and B", "A, B and C"."""
    items = [str(item) for item in items if str(item)]
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} {last} {items[-1]}"


def no_match_speech(match: DeviceMatch) -> str:
    """What to say when a spoken name fits no device, or more than one."""
    if not match.spoken:
        return NO_DEVICE_NAME
    if match.ambiguous:
        return f"More than one device matches {match.spoken}: {join_names(match.suggestions, 'or')}. Which one?"
    if match.suggestions:
        return f"Shepherd has no device called {match.spoken}. Did you mean {join_names(match.suggestions, 'or')}?"
    return f"Shepherd has no device called {match.spoken}."


def _count(number: int, one: str, many: str | None = None) -> str:
    return f"{number} {one if number == 1 else many or one + 's'}"


def _lower_first(text: str) -> str:
    # "Battery low" reads better mid-sentence in lower case; "LQI stuck" keeps its capitals.
    return text[:1].lower() + text[1:] if len(text) > 1 and not text[1].isupper() else text


def _span(days: float) -> str:
    """A number of days as a voice would say it."""
    days = max(0, round(days))
    if days < 60:
        return f"about {_count(days, 'day')}"
    if days < 730:
        return f"about {_count(round(days / 30), 'month')}"
    return f"about {_count(round(days / 365), 'year')}"


def _more(total: int, named: int) -> str:
    return f" And {total - named} more." if total > named else ""


def problems_speech(data: dict, limit: int = MAX_NAMED) -> str:
    """How many devices have an open warning, then the worst few with the reason."""
    rows = issue_rows(data, "warning")
    if not rows:
        notes = len(issue_rows(data, "info"))
        if notes:
            return f"No devices have problems. Shepherd has {_count(notes, 'smaller note')} in its Health tab."
        return "No devices have problems."
    by_device: dict[str, list[dict]] = {}
    for row in rows:
        by_device.setdefault(row["ieee"] or row["device"], []).append(row)
    named = []
    for issues in list(by_device.values())[:limit]:
        reasons = []
        for issue in issues:
            label = _lower_first(issue["issue"])
            if label and label not in reasons:
                reasons.append(label)
        named.append(f"{issues[0]['device']}: {join_names(reasons)}.")
    total = len(by_device)
    start = "1 device has a problem." if total == 1 else f"{total} devices have problems."
    return f"{start} {' '.join(named)}{_more(total, len(named))}"


def offline_speech(data: dict, limit: int = MAX_NAMED) -> str:
    """Which devices are offline now."""
    names = [row["device"] for row in device_rows(data, "offline")]
    if not names:
        return "Nothing is offline."
    start = "1 device is offline" if len(names) == 1 else f"{len(names)} devices are offline"
    return f"{start}: {join_names(names[:limit])}.{_more(len(names), min(limit, len(names)))}"


def _battery_type(name: str) -> str:
    return "of an unknown type" if name == "Unknown type" else name


def batteries_speech(data: dict, low_percent: int, days: int = BATTERY_DAYS, limit: int = MAX_NAMED) -> str:
    """Devices that need a battery within `days` days, what that takes by type, and what to buy
    after the spares in stock."""
    answer = battery_answer(data, days, low_percent)
    devices = answer["devices"]
    if not devices:
        return f"No batteries are due in the next {days} days."
    start = (
        f"1 device needs a battery in the next {days} days."
        if len(devices) == 1
        else f"{len(devices)} devices need a battery in the next {days} days."
    )
    types = []
    for btype, needed in sorted(answer["needed"].items(), key=lambda item: (-item[1], item[0])):
        text = f"{needed} {_battery_type(btype)}"
        if btype in answer["stock"]:
            stock, buy = answer["stock"][btype], answer["to_buy"][btype]
            text += f", {stock} in stock, {f'{buy} to buy' if buy else 'nothing to buy'}"
        types.append(text)
    need = f" You need {'; '.join(types)}." if types else ""
    charge = sum(1 for item in devices if item.get("rechargeable"))
    if charge:
        need += (
            " It only needs charging."
            if len(devices) == 1
            else f" {charge} only {'needs' if charge == 1 else 'need'} charging."
        )
    soonest = [
        f"{item['device']}, {'now' if item['days'] <= 0 else 'in ' + _span(item['days'])}" for item in devices[:limit]
    ]
    return f"{start}{need} Soonest: {'; '.join(soonest)}.{_more(len(devices), len(soonest))}"


def _number(value: Any) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _parse_time(value: Any) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _signal_sentence(record: dict) -> str:
    lqi = _number((record.get("metrics") or {}).get("lqi_24h"))
    if lqi is None:
        lqi = _number(record.get("lqi"))
    if lqi is not None:
        word = "strong" if lqi >= 100 else "fair" if lqi >= 50 else "weak"
        return f"Its signal is {word}, link quality {round(lqi)}."
    rssi = _number(record.get("rssi"))
    if rssi is not None:
        word = "strong" if rssi >= -60 else "fair" if rssi >= -75 else "weak"
        return f"Its signal is {word}, {round(rssi)} dBm."
    return ""


def _drop_outs(record: dict, now: datetime, days: int = DROP_OUT_DAYS) -> int:
    since = now - timedelta(days=days)
    count = 0
    for outage in record.get("outages") or []:
        start = _parse_time(outage.get("start")) if isinstance(outage, dict) else None
        if start is not None and start >= since:
            count += 1
    return count


def _battery_sentence(record: dict) -> str:
    level = _number(record.get("battery"))
    estimate = _number((record.get("metrics") or {}).get("battery_estimate_days"))
    left = f", {_span(estimate)} left" if estimate is not None else ""
    if level is not None:
        low = " and it reports the battery as low" if record.get("battery_low") is True else ""
        return f"Its battery is at {round(level)} percent{left}{low}."
    if record.get("battery_low") is True:
        return "It reports its battery as low."
    return f"Its battery has {_span(estimate)} left." if estimate is not None else ""


def device_speech(data: dict, ieee: str, now: datetime | None = None) -> str:
    """One device in a few sentences: online or not, signal, drop-outs, battery, open problems."""
    record = (data.get("devices") or {})[ieee]
    now = now or datetime.now(timezone.utc)
    name = device_name(record)
    offline = record.get("availability") == "offline"
    sentences = []
    if offline:
        since = _parse_time(record.get("availability_since"))
        gap = (now - since).total_seconds() if since else None
        if gap is None or gap < 0:
            sentences.append(f"{name} is offline.")
        elif gap < 2 * 3600:
            sentences.append(f"{name} has been offline for about {_count(max(1, round(gap / 60)), 'minute')}.")
        elif gap < 2 * 86400:
            sentences.append(f"{name} has been offline for about {_count(round(gap / 3600), 'hour')}.")
        else:
            sentences.append(f"{name} has been offline for {_span(gap / 86400)}.")
    elif record.get("availability") == "online":
        sentences.append(f"{name} is online.")
    else:
        sentences.append(f"Shepherd doesn't know yet whether {name} is online.")
    if not offline:
        sentences.append(_signal_sentence(record))
    drops = _drop_outs(record, now)
    if drops:
        sentences.append(f"It dropped out {_count(drops, 'time')} in the last {DROP_OUT_DAYS} days.")
    elif not offline:
        sentences.append(f"No drop-outs in the last {DROP_OUT_DAYS} days.")
    sentences.append(_battery_sentence(record))
    labels = []
    for row in issue_rows(data, "warning"):
        label = _lower_first(row["issue"])
        if row["ieee"] == ieee and label and label not in labels:
            labels.append(label)
    if labels:
        noun = "Open problem" if len(labels) == 1 else "Open problems"
        sentences.append(f"{noun}: {join_names(labels)}.")
    return " ".join(s for s in sentences if s)


def _score_drag(entry: dict) -> str:
    """The part of a network's score that costs it the most points, in words. Empty at full marks."""
    parts = entry.get("parts") or {}
    lost = {
        key: SCORE_WEIGHTS[key] * (1 - share)
        for key, share in parts.items()
        if key in SCORE_WEIGHTS and _number(share) is not None
    }
    if not lost:
        return ""
    worst = max(lost, key=lambda key: lost[key])
    if lost[worst] < 0.5:
        return ""
    online, total = _number(entry.get("online")), _number(entry.get("total"))
    if worst == "online" and online is not None and total is not None:
        offline = round(total - online)
        return f"{offline} of {round(total)} devices {'is' if offline == 1 else 'are'} offline"
    if worst == "lqi":
        if _number(entry.get("lqi")) is not None:
            return f"link quality is low, {round(entry['lqi'])} on average"
        if _number(entry.get("signal")) is not None:
            return f"signal is weak, {round(entry['signal'])} dBm on average"
        return "signal is weak"
    backup, backup_of = _number(entry.get("backup")), _number(entry.get("backup_of"))
    if worst == "backup" and backup is not None and backup_of is not None:
        alone = round(backup_of - backup)
        return f"{_count(alone, 'device depends', 'devices depend')} on a single router"
    if worst == "problems" and _number(entry.get("problems")) is not None:
        warnings = round(entry["problems"])
        return "there is 1 open warning" if warnings == 1 else f"there are {warnings} open warnings"
    return ""


def _score_change(entry: dict) -> str:
    then = _number((entry.get("week") or {}).get("score"))
    now = _number(entry.get("score"))
    if then is None or now is None or round(now) == round(then):
        return ""
    points = _count(abs(round(now - then)), "point")
    return f", {'up' if now > then else 'down'} {points} from a week ago"


def score_speech(data: dict) -> str:
    """Each network's score out of 100, the change over a week, and what pulls it down most."""
    scores = {
        topic: entry
        for topic, entry in (data.get("mesh_scores") or {}).items()
        if isinstance(entry, dict) and _number(entry.get("score")) is not None
    }
    if not scores:
        return "Shepherd has no network score yet."
    sentences = []
    # With three networks or more, only the lowest says what pulls it down: the rest would be a speech.
    lowest = min(scores, key=lambda topic: scores[topic]["score"])
    for topic, entry in sorted(scores.items(), key=lambda item: network_label(item[0]).lower()):
        value = round(entry["score"])
        if len(scores) == 1:
            sentence = f"Your network score is {value} out of 100{_score_change(entry)}."
        else:
            sentence = f"The {network_label(topic)} network scores {value} out of 100{_score_change(entry)}."
        drag = _score_drag(entry) if len(scores) < 3 or topic == lowest else ""
        if drag:
            sentence += f" The main thing pulling it down: {drag}."
        sentences.append(sentence)
    return " ".join(sentences)


def battery_replaced_speech(name: str) -> str:
    return f"OK, I recorded a new battery for {name} today."


def battery_replace_failed_speech(name: str, error: Any) -> str:
    return f"Shepherd couldn't record the battery change for {name}: {str(error).rstrip('.')}."
