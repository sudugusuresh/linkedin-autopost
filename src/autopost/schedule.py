"""Weekly publishing slots per track, and the systemd timers that draft ahead of them.

    python -m autopost.schedule show                      # next slot + draft time per track
    python -m autopost.schedule systemd --out deploy/systemd   # write unit files

Each track publishes at `publish_day publish_time` (IST). Its draft timer fires
`draft_lead_hours` earlier and runs `python -m autopost.pipeline run --track <key>`.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

from autopost.config import WEEKDAYS, AppConfig, TrackCfg, load


def _hhmm(value: str) -> time:
    hh, mm = value.split(":")
    return time(int(hh), int(mm))


def next_slot(track: TrackCfg, now: datetime) -> datetime:
    """The next publish datetime at or after `now - lead` window (tz-aware, in now's tz).

    A draft made inside the lead window (or a little late) belongs to today's slot even if
    the slot time has just passed, so late approvals publish immediately.
    """
    target = WEEKDAYS.index(track.publish_day)
    t = _hhmm(track.publish_time)
    for add in range(0, 8):
        day = (now + timedelta(days=add)).date()
        if day.weekday() != target:
            continue
        slot = datetime.combine(day, t, tzinfo=now.tzinfo)
        if slot + timedelta(hours=6) >= now:  # today's slot still "current" for 6h after
            return slot
    raise RuntimeError("unreachable")


def draft_time(track: TrackCfg) -> tuple[str, str]:
    """(weekday, HH:MM) the draft timer fires: slot minus lead hours (may roll back a day)."""
    slot = datetime.combine(datetime(2026, 1, 5).date(), _hhmm(track.publish_time))  # a Monday
    slot += timedelta(days=WEEKDAYS.index(track.publish_day))
    start = slot - timedelta(hours=track.draft_lead_hours)
    return WEEKDAYS[start.weekday()], start.strftime("%H:%M")


def track_for_now(cfg: AppConfig, now: datetime | None = None) -> str | None:
    """Track whose draft window contains `now` (used when --track is omitted)."""
    now = now or cfg.now()
    for key, track in cfg.tracks.items():
        slot = next_slot(track, now)
        if slot - timedelta(hours=track.draft_lead_hours + 1) <= now <= slot + timedelta(hours=1):
            return key
    return None


SERVICE = """[Unit]
Description=linkedin-autopost: draft the %i track and send it to Telegram
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=autopost
Group=autopost
WorkingDirectory=/opt/autopost
Environment=AUTOPOST_ENV=aws
Environment=AWS_DEFAULT_REGION={region}
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/autopost/.venv/bin/python -m autopost.pipeline run --track %i
TimeoutStartSec=45min
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
"""

TIMER = """[Unit]
Description=Draft the {key} track ({title}) for {day} {time} IST

[Timer]
OnCalendar={draft_day} {draft_time} {tz}
Persistent=true
Unit=autopost-draft@{key}.service

[Install]
WantedBy=timers.target
"""


def systemd_units(cfg: AppConfig) -> dict[str, str]:
    tz = "Asia/Kolkata" if cfg.timezone == "Asia/Calcutta" else cfg.timezone
    units = {"autopost-draft@.service": SERVICE.format(region=cfg.aws.region)}
    for key, track in cfg.tracks.items():
        dday, dtime = draft_time(track)
        units[f"autopost-draft-{key}.timer"] = TIMER.format(
            key=key, title=track.title, day=track.publish_day, time=track.publish_time,
            draft_day=dday, draft_time=dtime, tz=tz)
    return units


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m autopost.schedule")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show")
    p = sub.add_parser("systemd")
    p.add_argument("--out", required=True, help="directory to write unit files into")
    args = ap.parse_args(argv)
    cfg = load(with_secrets=False)

    if args.cmd == "show":
        now = cfg.now()
        for key, track in cfg.tracks.items():
            dday, dtime = draft_time(track)
            print(f"{key:14} {track.title}\n{'':14} publish {track.publish_day} "
                  f"{track.publish_time} IST (next {next_slot(track, now):%a %d %b %H:%M}), "
                  f"draft {dday} {dtime}")
        return 0
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, text in systemd_units(cfg).items():
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        print(out / name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
