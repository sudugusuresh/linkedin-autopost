# ADR-0005: One flag selects local or S3 storage for run artifacts

- Status: accepted
- Date: 2026-11-26

## Context
Images and research files accumulate on the instance and aren't backed up. The owner wants
the folder layout configurable and S3 as an option.

## Decision
`storage.backend: local | s3` in config.yaml. Files are always produced in a local working
folder (`data_dir/<run_dir_pattern>`) because Playwright, the vision check and the LinkedIn
upload need real files. With `s3`, `Storage.persist` uploads them under
`<prefix><same layout>` and the database stores `s3://` references; `Storage.fetch`
downloads into `data/cache/` when the bot needs them. Patterns are validated at startup.
The SQLite database always stays local.

## Consequences
- Switching back to `local` keeps old `s3://` drafts readable while IAM allows GetObject.
- IAM needs `s3:PutObject/GetObject` on the prefix only when the backend is s3.
- Database backup is still a separate concern (DEPLOY.md cron to S3).

## Alternatives considered
- S3 only: breaks local development without AWS.
- Mount S3 as a filesystem: extra moving parts on a small instance.
