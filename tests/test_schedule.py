from datetime import datetime
from zoneinfo import ZoneInfo

from autopost.schedule import draft_time, next_slot, systemd_units, track_for_now

IST = ZoneInfo("Asia/Calcutta")
SUN = datetime(2026, 11, 29, tzinfo=IST)  # a Sunday


def test_requested_schedule(cfg):
    t = cfg.tracks
    assert (t["tech_news"].publish_day, t["tech_news"].publish_time) == ("Sun", "21:00")
    assert (t["ai_hacks"].publish_day, t["ai_hacks"].publish_time) == ("Wed", "21:00")
    assert (t["smb_ai_tools"].publish_day, t["smb_ai_tools"].publish_time) == ("Fri", "21:00")
    assert [t[k].library_section for k in ("tech_news", "ai_hacks", "smb_ai_tools")] == [1, 2, 3]


def test_next_slot(cfg):
    tech = cfg.tracks["tech_news"]
    assert next_slot(tech, SUN.replace(hour=18)) == SUN.replace(hour=21)
    assert next_slot(tech, SUN.replace(hour=22)) == SUN.replace(hour=21)  # just passed: today's
    monday = datetime(2026, 11, 30, 9, tzinfo=IST)
    assert next_slot(tech, monday) == datetime(2026, 12, 6, 21, tzinfo=IST)
    wed = next_slot(cfg.tracks["ai_hacks"], monday)
    assert wed == datetime(2026, 12, 2, 21, tzinfo=IST) and wed.weekday() == 2


def test_draft_time_is_lead_hours_before(cfg):
    assert draft_time(cfg.tracks["tech_news"]) == ("Sun", "18:00")
    assert draft_time(cfg.tracks["smb_ai_tools"]) == ("Fri", "18:00")
    early = cfg.tracks["tech_news"].model_copy(update={"publish_time": "01:00"})
    assert draft_time(early) == ("Sat", "22:00")  # rolls back a day


def test_track_for_now(cfg):
    assert track_for_now(cfg, SUN.replace(hour=18)) == "tech_news"
    assert track_for_now(cfg, datetime(2026, 12, 2, 18, 5, tzinfo=IST)) == "ai_hacks"
    assert track_for_now(cfg, datetime(2026, 12, 4, 18, 0, tzinfo=IST)) == "smb_ai_tools"
    assert track_for_now(cfg, datetime(2026, 12, 1, 18, 0, tzinfo=IST)) is None  # Tuesday


def test_systemd_units(cfg):
    units = systemd_units(cfg)
    assert "ExecStart=/opt/autopost/.venv/bin/python -m autopost.pipeline run --track %i" \
        in units["autopost-draft@.service"]
    tech = units["autopost-draft-tech_news.timer"]
    assert "OnCalendar=Sun 18:00 Asia/Kolkata" in tech
    assert "Unit=autopost-draft@tech_news.service" in tech and "Persistent=true" in tech
    assert "OnCalendar=Wed 18:00" in units["autopost-draft-ai_hacks.timer"]
    assert "OnCalendar=Fri 18:00" in units["autopost-draft-smb_ai_tools.timer"]
