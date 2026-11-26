from autopost.store import Store

from .test_draft import draft_dict


def make(tmp_path, dry_run=False):
    s = Store(tmp_path / "db.sqlite")
    run = s.create_run("topic", dry_run=dry_run)
    d = draft_dict("text", claims=["c"], slug="agents-in-prod")
    did = s.add_draft(run_id=run, draft=d, image_path="x.png", html_path="x.html",
                      visibility="CONNECTIONS", char_count=4, issues={"vision_issues": []},
                      dry_run=dry_run)
    return s, did


def test_lifecycle(tmp_path):
    s, did = make(tmp_path)
    row = s.get_draft(did)
    assert row.status == "pending" and row.fact_check[0]["claim"] == "c"
    assert s.recent_topics() == ["agents-in-prod"]

    assert s.claim_for_publish(did, "PUBLIC") is True
    assert s.claim_for_publish(did, "PUBLIC") is False  # double tap cannot double post
    s.mark_posted(did, "urn:li:share:1")
    row = s.get_draft(did)
    assert row.status == "posted" and row.visibility == "PUBLIC"
    assert s.reject(did) is False


def test_failed_can_be_retried(tmp_path):
    s, did = make(tmp_path)
    s.claim_for_publish(did, "CONNECTIONS")
    s.mark_failed(did, "TokenExpired")
    assert s.get_draft(did).status == "failed"
    assert s.claim_for_publish(did, "CONNECTIONS") is True


def test_edit_and_reject(tmp_path):
    s, did = make(tmp_path)
    s.update_text(did, "new text", 8, {"validation_errors": ["x"]})
    assert s.get_draft(did).post_text == "new text"
    s.update_image(did, "y.png", "y.html", {})
    assert s.get_draft(did).image_version == 2
    assert s.reject(did) is True
    assert s.recent_topics() == []
    assert s.status_counts() == {"rejected": 1}


def test_dry_run_drafts_never_publish(tmp_path):
    s, did = make(tmp_path, dry_run=True)
    assert s.claim_for_publish(did, "CONNECTIONS") is False
    assert s.recent_topics() == [] and s.last_draft() is None


def test_topics_history(tmp_path):
    s = Store(tmp_path / "db.sqlite")
    s.add_topic("a", "A")
    s.add_topic("a", "A again")
    s.add_topic("b")
    assert s.recent_topics() == ["a", "b"]


def test_scheduled_lifecycle(tmp_path):
    s, did = make(tmp_path)
    assert s.schedule(did, "PUBLIC", "2026-11-29T21:00:00+05:30") is True
    row = s.get_draft(did)
    assert row.status == "scheduled" and row.publish_at.startswith("2026-11-29T21:00")
    assert s.recent_topics() == ["agents-in-prod"]
    assert s.claim_for_publish(did, "PUBLIC") is False  # scheduled can't be re-approved
    assert s.due_scheduled("2026-11-29T15:29:00+00:00") == []  # 20:59 IST
    assert [r.id for r in s.due_scheduled("2026-11-29T15:30:00+00:00")] == [did]  # 21:00 IST
    assert s.claim_scheduled(did) is True and s.claim_scheduled(did) is False
    assert s.get_draft(did).status == "approved"


def test_scheduled_can_be_cancelled(tmp_path):
    s, did = make(tmp_path)
    s.schedule(did, "CONNECTIONS", "2026-11-29T21:00:00+05:30")
    assert s.reject(did) is True
    assert s.due_scheduled("2027-01-01T00:00:00+00:00") == []
    assert s.claim_scheduled(did) is False


def test_track_and_publish_at_saved_and_migrated(tmp_path):
    import sqlite3

    db = tmp_path / "old.sqlite"
    with sqlite3.connect(db) as c:  # a database from before tracks existed
        c.execute("CREATE TABLE drafts (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, "
                  "status TEXT NOT NULL DEFAULT 'pending', post_type TEXT, topic_slug TEXT, "
                  "post_text TEXT NOT NULL, fact_check_json TEXT NOT NULL DEFAULT '[]', "
                  "draft_json TEXT NOT NULL, alt_text TEXT, date_hook TEXT, image_path TEXT, "
                  "html_path TEXT, image_version INTEGER NOT NULL DEFAULT 1, "
                  "visibility TEXT NOT NULL DEFAULT 'CONNECTIONS', char_count INTEGER, "
                  "issues_json TEXT NOT NULL DEFAULT '{}', dry_run INTEGER NOT NULL DEFAULT 0, "
                  "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, posted_urn TEXT, "
                  "posted_at TEXT, error TEXT)")
    s = Store(db)
    did = s.add_draft(run_id=None, draft=draft_dict("t"), image_path=None, html_path=None,
                      visibility="CONNECTIONS", char_count=1, track="tech_news",
                      publish_at="2026-11-29T21:00:00+05:30")
    row = s.get_draft(did)
    assert row.track == "tech_news" and row.publish_at == "2026-11-29T21:00:00+05:30"
