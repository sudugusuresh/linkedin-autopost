---
description: Write release notes for the changes since the last release/tag
argument-hint: [since: tag, commit or date]
---

Write release notes for linkedin-autopost covering changes since `$ARGUMENTS`
(default: the latest git tag; if there is no git history, ask what changed).

Use `git log --oneline <since>..HEAD` and `git diff --stat <since>..HEAD`. Group into:
**New**, **Changed**, **Fixed**, **Ops / deploy** (config.yaml keys, systemd timers, IAM,
SSM parameters that must be added on the server) and **Breaking**. Call out anything the
operator must do on EC2 (re-run setup_ec2.sh, restart autopost-bot, new secrets).
Plain, short bullets. Don't invent changes that aren't in the history.
