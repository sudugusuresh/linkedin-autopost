# deploy/: EC2 deployment files

- Target: Ubuntu 24.04, ap-south-1, user `autopost`, code in /opt/autopost, no inbound ports.
- `setup_ec2.sh` must stay idempotent (safe to re-run for updates) and run as root.
- `systemd/` holds **generated reference copies**: the real units are produced on the
  server by `python -m autopost.schedule systemd`. After changing `tracks:` in config.yaml,
  refresh them with `python -m autopost.schedule systemd --out deploy/systemd`. Don't hand-edit.
- `autopost-bot.service` is hand-written; it must keep `Restart=always` (it also publishes
  scheduled posts).
- `iam-policy.json`: least privilege only: SSM `/autopost/*`, KMS via SSM, S3 under the
  artifacts prefix. Replace `YOUR-BUCKET` before attaching. Never add access keys anywhere.
- Shell scripts: `bash -n` must pass; keep LF line endings.
- Step-by-step for humans: DEPLOY.md and docs/runbooks/.
