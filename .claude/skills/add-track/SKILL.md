---
name: add-track
description: Add, remove or reschedule a posting track (topic + weekly slot) in linkedin-autopost. Use when the user wants a new topic stream, a different day/time, or a different lead time.
---

# Add or change a track

A track = one `## N.` section of "AI & Tech Link Library.md" + one entry under `tracks:`
in config.yaml + one systemd timer on the server.

## Steps
1. **Library**: make sure the section exists in `AI & Tech Link Library.md` as
   `## N. Title`, with links formatted `- [Title](https://url) — note` (optionally under
   `### A. Subgroup`). Keep numbering unique.
2. **config.yaml → tracks**: add a key (snake_case, used in CLI, file paths, timer names):
   ```yaml
   my_track:
     library_section: 4
     title: "..."
     publish_day: Tue          # Mon..Sun
     publish_time: "21:00"     # IST
     draft_lead_hours: 3       # draft arrives this long before the slot
     lookback_days: 14
     post_types: [how_to, deep_dive]   # from POST_INSTRUCTIONS.md §2
     hashtags: "#AI ... (7-8)"
     brief: >- what this track is about and how to research it
   ```
3. **Check**: `python -m autopost.schedule show` and
   `python -m pytest -q tests/test_schedule.py tests/test_content.py`.
   Update `test_requested_schedule` in tests/test_schedule.py if the schedule changed.
4. **Try it**: `python -m autopost.pipeline run --track my_track --dry-run`.
5. **Server**: regenerate timers by re-running `deploy/setup_ec2.sh` (it calls
   `python -m autopost.schedule systemd`), then
   `sudo systemctl enable --now autopost-draft-my_track.timer`. Refresh the reference
   copies with `python -m autopost.schedule systemd --out deploy/systemd`.
6. Update the schedule table in README.md and CLAUDE.md.

Removing a track: delete the config entry, then on the server
`sudo systemctl disable --now autopost-draft-<key>.timer` and remove the unit file.
