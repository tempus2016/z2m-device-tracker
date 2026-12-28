"""Community device ratings: check new rating issues, and rebuild community_ratings.json from them.

Usage:
    python scripts/community_ratings.py check EVENT.json   check the issue in a GitHub `issues` event
    python scripts/community_ratings.py build              rebuild the ratings file from GitHub
    python scripts/community_ratings.py build issues.json  rebuild from a saved list of issues

`check` prints a JSON object, {"valid": bool, "message": markdown for the issue comment}.
`build` reads every issue labelled `rating` (except `invalid-rating` and `rating-rejected`),
keeps the newest report per person per model, writes z2m_tracker/app/community_ratings.json
and prints a one-line summary. It needs GITHUB_TOKEN (read access) unless given a file.
Reports from GitHub accounts younger than MIN_ACCOUNT_DAYS wait until the account is old enough,
so a verdict can't be set with accounts made for the purpose. When RATINGS_CHANGES names a file,
the verdicts that changed are written there as Markdown with the issues behind each, for the
pull request a maintainer reviews.

A firmware report (`type: firmware`) comes through the same issues with the same label: it is checked
and counted here too, into the file's `firmware` part, one per GitHub account per model and version.

The report formats live in z2m_tracker/app/community.py and firmware_reports.py, so the app and this script always agree.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "z2m_tracker" / "app"))

import community  # noqa: E402 - needs the path above
import firmware_reports  # noqa: E402

TARGET = ROOT / "z2m_tracker" / "app" / "community_ratings.json"
API = f"https://api.github.com/repos/{community.REPO}/issues"
USERS_API = "https://api.github.com/users"
EXCLUDED = {"invalid-rating", "rating-rejected"}
MAX_PAGES = 100
MIN_ACCOUNT_DAYS = 30


def read_issue(issue: dict) -> tuple[dict | None, list[str]]:
    """The clean report in an issue, with its comment and date, or None and the problems.

    A firmware report has `type: firmware` and no comment: text typed into the form's comment box is dropped."""
    sections = community.parse_issue(issue.get("body") or "")
    parsed = community.parse_report(sections.get("report", ""))
    firmware = firmware_reports.is_firmware(parsed)
    report, errors = firmware_reports.validate(parsed) if firmware else community.validate(parsed)
    if report is None:
        return None, errors
    if not firmware:
        report["comment"] = community.clean_comment(sections.get("comment", ""))
    report["date"] = str(issue.get("created_at") or "")[:10] or None
    return report, []


def check(event_path: str) -> dict:
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    report, errors = read_issue(event.get("issue") or {})
    if report is None:
        problems = "\n".join(f"- {e}" for e in errors)
        return {
            "valid": False,
            "message": "Thanks for the report. It couldn't be read, so it isn't counted yet:\n\n"
            f"{problems}\n\nThe easiest fix is to open **Share your experience** (or **How did the update go?** for "
            "a firmware update) from the device's **Community** tab "
            "in the Shepherd sidebar again, which fills the report in for you. Editing this issue so the "
            "report is right also works: it's checked again after every edit.",
        }
    # In a code span, so a vendor or model can't add links or @mentions to the bot's comment.
    name = f"{report['vendor']} {report['model']}".replace("`", "'")
    if report.get("type") == firmware_reports.TYPE:
        # The version can only hold letters, digits and version punctuation (firmware_reports.VERSION_RE).
        return {
            "valid": True,
            "message": f"Thanks for reporting on firmware `{report['version']}` for the `{name}`. It's counted from "
            "the next weekly rebuild, which reaches Shepherd within a day after that. To change your report later, "
            "send it again from the sidebar: your newest one for a version replaces the one before.",
        }
    return {
        "valid": True,
        "message": f"Thanks for rating the `{name}`. It's counted in the community "
        "ratings from the next weekly rebuild, which reaches Shepherd within a day after that. "
        "To change your rating later, share it again from the sidebar: your newest one replaces this one.",
    }


def api_headers() -> dict[str, str]:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "z2m-tracker-ratings"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_account_dates(issues: list[dict]) -> dict[str, str]:
    """When each rating author's GitHub account was made: {login: ISO date}. Deleted accounts are left out."""
    dates: dict[str, str] = {}
    headers = api_headers()
    for login in sorted({author(i) for i in issues} - {""}):
        if not re.fullmatch(r"[a-z0-9-]{1,39}(\[bot\])?", login):
            continue
        request = urllib.request.Request(f"{USERS_API}/{login}", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - fixed https URL
                dates[login] = str(json.loads(response.read().decode("utf-8")).get("created_at") or "")
        except urllib.error.HTTPError as err:
            if err.code != 404:
                raise
    return dates


def author(issue: dict) -> str:
    return str((issue.get("user") or {}).get("login") or "").lower()


def fetch_issues() -> list[dict]:
    headers = api_headers()
    issues: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        url = f"{API}?labels={community.LABEL}&state=all&per_page=100&page={page}&sort=created&direction=desc"
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - fixed https URL
            batch = json.loads(response.read().decode("utf-8"))
        issues.extend(i for i in batch if "pull_request" not in i)
        if len(batch) < 100:
            break
    return issues


def newest_first(issues: list[dict]) -> list[dict]:
    return sorted(issues, key=lambda i: str(i.get("created_at") or ""), reverse=True)


def newest_account(accounts: dict[str, str] | None, today: str) -> str:
    """The last day an account can have been made on for its reports to count."""
    if accounts is None:
        return ""
    day = datetime.strptime(today[:10], "%Y-%m-%d") if today else datetime.now(timezone.utc)
    return (day - timedelta(days=MIN_ACCOUNT_DAYS)).strftime("%Y-%m-%d")


def labelled(issue: dict) -> bool:
    labels = {str(label.get("name")) for label in issue.get("labels") or [] if isinstance(label, dict)}
    return community.LABEL in labels and not labels & EXCLUDED


def old_enough(issue: dict, accounts: dict[str, str] | None, newest: str) -> bool:
    return accounts is None or "" < accounts.get(author(issue), "")[:10] <= newest


def collect_firmware(issues: list[dict], accounts: dict[str, str] | None = None, today: str = "") -> list[dict]:
    """Valid firmware reports, newest first, one per GitHub account per model and version.

    The same rules as collect(): the label, and an account that is MIN_ACCOUNT_DAYS old."""
    newest = newest_account(accounts, today)
    reports, seen = [], set()
    for issue in newest_first(issues):
        report, _ = read_issue(issue) if labelled(issue) else (None, [])
        if report is None or report.get("type") != firmware_reports.TYPE or not old_enough(issue, accounts, newest):
            continue
        once = (author(issue), community.model_key(report["vendor"], report["model"]), report["version"])
        if once in seen:
            continue
        seen.add(once)
        report["issue"] = issue.get("number")
        reports.append(report)
    return reports


def collect(issues: list[dict], accounts: dict[str, str] | None = None, today: str = "") -> tuple[list[dict], int]:
    """Valid reports, newest first, one per GitHub account per model and one per install per model.

    With accounts ({login: when the account was made}), a report only counts once its author's
    account is MIN_ACCOUNT_DAYS old; an author missing from it (a deleted account) doesn't count.
    Firmware reports are left to collect_firmware().
    """
    reports, skipped = [], 0
    newest = newest_account(accounts, today)
    seen_user: set[tuple[str, str]] = set()
    seen_reporter: set[tuple[str, str]] = set()
    for issue in newest_first(issues):
        if not labelled(issue):
            skipped += 1
            continue
        report, _ = read_issue(issue)
        if report is None:
            skipped += 1
            continue
        if report.get("type") == firmware_reports.TYPE:
            continue
        key = community.model_key(report["vendor"], report["model"])
        user = author(issue)
        if not old_enough(issue, accounts, newest):
            skipped += 1
            continue
        if (user, key) in seen_user or (report["reporter"], key) in seen_reporter:
            skipped += 1
            continue
        seen_user.add((user, key))
        seen_reporter.add((report["reporter"], key))
        report["issue"] = issue.get("number")
        reports.append(report)
    return reports, skipped


def changes(old: dict, models: dict, reports: list[dict]) -> str:
    """Markdown for the pull request: each model whose verdict changed, with the issues counted for it."""
    behind: dict[str, list[int]] = {}
    for report in reports:
        if isinstance(report.get("issue"), int):
            behind.setdefault(community.model_key(report["vendor"], report["model"]), []).append(report["issue"])
    lines = []
    for key in sorted(set(old) | set(models)):
        before = (old.get(key) or {}).get("verdict") if isinstance(old.get(key), dict) else None
        entry = models.get(key) or {}
        after = entry.get("verdict")
        if before == after:
            continue
        # In a code span, so a vendor or model can't add links or @mentions to the pull request.
        name = f"{entry.get('vendor', '')} {entry.get('model', '')}".strip() or key
        name = name.replace("`", "'")
        counts = entry.get("counts") or {}
        tally = ", ".join(f"{counts.get(k, 0)} {k}" for k in ("recommend", "ok", "avoid"))
        issues = " ".join(f"#{n}" for n in sorted(behind.get(key, []))) or "none"
        lines.append(f"- `{name}`: {before or 'no verdict'} → {after or 'no verdict'} ({tally}). Issues: {issues}")
    if not lines:
        return "No verdict changed."
    return "Verdicts that changed (check the issues before merging):\n\n" + "\n".join(lines)


def firmware_changes(old: dict, firmware: dict, reports: list[dict]) -> str:
    """Markdown for the pull request: each firmware version whose counts changed, with the issues behind it."""
    lines = []
    for key, model in firmware.items():
        before = ((old.get(key) or {}).get("versions") or {}) if isinstance(old.get(key), dict) else {}
        for version, tally in model["versions"].items():
            if before.get(version) == tally:
                continue
            behind = sorted(
                r["issue"]
                for r in reports
                if isinstance(r.get("issue"), int)
                and r["version"] == version
                and community.model_key(r["vendor"], r["model"]) == key
            )
            name = f"{model['vendor']} {model['model']}".replace("`", "'")
            lines.append(
                f"- `{name}` `{version}`: worked for {tally['worked']}, broke something for {tally['broke']}. "
                f"Issues: {' '.join(f'#{n}' for n in behind) or 'none'}"
            )
    return "\n\nFirmware reports that changed:\n\n" + "\n".join(lines) if lines else ""


def build(argv: list[str]) -> int:
    if argv:
        issues = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        accounts = None
    else:
        issues = fetch_issues()
        accounts = fetch_account_dates(issues)
    reports, skipped = collect(issues, accounts)
    updates = collect_firmware(issues, accounts)
    firmware = firmware_reports.aggregate(updates)
    models = community.aggregate(reports)
    old = json.loads(TARGET.read_text(encoding="utf-8")) if TARGET.exists() else {}
    if os.environ.get("RATINGS_CHANGES"):
        text = changes(old.get("models") or {}, models, reports)
        text += firmware_changes(old.get("firmware") or {}, firmware, updates)
        Path(os.environ["RATINGS_CHANGES"]).write_text(text + "\n", encoding="utf-8")
    if old.get("models") == models and (old.get("firmware") or {}) == firmware:
        print(f"community_ratings.json: no change ({len(models)} models)")
        return 0
    updated = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = community.ratings_file(models, updated, firmware)
    # One value per line, so the pull request shows what changed.
    TARGET.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    rated = sum(1 for m in models.values() if m["verdict"])
    print(
        f"community_ratings.json: {len(old.get('models') or {})} -> {len(models)} models, "
        f"{len(reports)} reports, {rated} with a verdict, {len(updates)} firmware reports, {skipped} issues skipped"
    )
    return 0


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "check":
        print(json.dumps(check(argv[2])))
        return 0
    if len(argv) >= 2 and argv[1] == "build":
        return build(argv[2:])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
