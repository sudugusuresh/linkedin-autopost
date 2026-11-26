# Product spec: linkedin-autopost

Owner: Suresh Kumar Sudugu · Status: live (v0.1) · Last updated: 2026-11-26

## Goal
Publish three researched, well-designed LinkedIn posts a week with minutes of human effort:
the system researches, writes and designs; Suresh only reviews and approves on his phone.

## Requirements

### Content
| ID | Requirement |
|---|---|
| C1 | Three tracks, each sourced from one section of `AI & Tech Link Library.md`: tech news (§1), AI hacks and productivity tips (§2), AI tools for small business gaps (§3). |
| C2 | Research starts from the library's sites and finds their newest posts; it may only cite URLs actually seen in that run. |
| C3 | Posts follow `POST_INSTRUCTIONS.md` §1-4 (voice, six post types, structure, hashtags, light-theme image), avoid topics in the post log (§9) and the last 30 days. |
| C4 | Every number in a post is backed by a fact-check claim with a source URL; the list is shown to Suresh, not posted. |
| C5 | Each post has a 1080×1350 PNG with the footer "Suresh Kumar Sudugu" + CTA, no logos or real people, checked for overflow, empty space and broken emoji. |

### Schedule
| ID | Requirement |
|---|---|
| S1 | tech_news publishes Sunday 21:00 IST, ai_hacks Wednesday 21:00, smb_ai_tools Friday 21:00. |
| S2 | Drafts arrive in Telegram 3 h before the slot (configurable). |
| S3 | A draft approved before its slot is published at the slot; after the slot, immediately. On-demand drafts publish on approval. |

### Control and safety
| ID | Requirement |
|---|---|
| A1 | Nothing is published without Suresh tapping Approve and confirming Yes in Telegram. |
| A2 | Suresh can edit text, re-render the image, reject, cancel a scheduled post or post it now. |
| A3 | Nothing is ever deleted from LinkedIn by the system. |
| A4 | Only Suresh's Telegram chat id can control the bot. |
| A5 | Secrets live only in `.env` (local) or SSM SecureString (AWS); never in git or logs. |

### Operations
| ID | Requirement |
|---|---|
| O1 | Runs on one EC2 instance (ap-south-1) with no inbound ports. |
| O2 | Warns 7 days before the 60-day LinkedIn token expires. |
| O3 | Run artifacts stored locally or in S3, selected by one flag (`storage.backend`). |
| O4 | Uses the official LinkedIn Posts/Images API (no browser automation). |

## Out of scope (for now)
Video posts, automatic comment replies, analytics, posting to company pages or groups.
See guide Phase 8 for the later roadmap.
