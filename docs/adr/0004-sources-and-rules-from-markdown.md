# ADR-0004: Sources and writing rules are read from the owner's Markdown files at run time

- Status: accepted
- Date: 2026-11-26

## Context
Suresh already maintains `POST_INSTRUCTIONS.md` (profile, post types, writing rules, image
design, post log, reference posts) and `AI & Tech Link Library.md` (curated sources).
Copying them into prompts would drift.

## Decision
`autopost.content` parses numbered `## N.` sections from both files on every run.
config.yaml chooses which instruction sections feed drafting (`[1,2,3,4,9,10]`) and image
rendering (`[1,4]`), and which library section feeds each track. `prompts/content_rules.md`
holds only automation-specific additions (plain text for the API, numbers ↔ fact-check).

## Consequences
- Editing either file changes the next run, no deploy of code needed (just `git pull`).
- The files' heading format is now an interface: tests in tests/test_content.py guard it.
- Research may cite only URLs seen in the run (library + fetched/searched pages).

## Alternatives considered
- Copy the rules into prompts/content_rules.md: duplicated, goes stale.
- Hard-coded RSS feeds: most library sources have no feed; web fetch reads their index pages.
