# Deploying linkedin-autopost to AWS EC2

Target: Ubuntu 24.04, t3.small (2 GB RAM minimum for Chromium), 20 GB gp3, region
ap-south-1 (Mumbai). The bot polls Telegram over outbound HTTPS, so **no inbound ports**.

## 1. Secrets in SSM (once, from your laptop)

```bash
R=ap-south-1
for k in anthropic_api_key linkedin_client_id linkedin_client_secret \
         telegram_bot_token telegram_chat_id; do
  read -rsp "$k: " v; echo
  aws ssm put-parameter --region $R --name "/autopost/$k" --type SecureString \
      --value "$v" --overwrite >/dev/null
done
# LinkedIn token, expiry and person URN are written by the OAuth helper:
AUTOPOST_ENV=local python -m autopost.oauth_helper --store ssm
```

Check (names only, never print values): `aws ssm get-parameters-by-path --path /autopost/ --query "Parameters[].Name"`

## 2. IAM role

1. IAM -> Policies -> Create policy -> JSON -> paste `deploy/iam-policy.json` -> name
   `autopost-ssm`.
2. IAM -> Roles -> Create role -> AWS service: EC2 -> attach `autopost-ssm` and
   `AmazonSSMManagedInstanceCore` (for Session Manager) -> name `autopost-ec2`.

No access keys ever go on the instance.

## 3. Launch the instance

- AMI: Ubuntu Server 24.04 LTS, type **t3.small**, 20 GB gp3, region **ap-south-1**.
- IAM instance profile: `autopost-ec2`.
- Security group: **no inbound rules** (use Session Manager). If you must use SSH,
  allow port 22 from your IP only.

## 4. Repo access

The repo is private. Either add a read-only **deploy key**:

```bash
sudo -u autopost ssh-keygen -t ed25519 -N "" -f /home/autopost/.ssh/id_ed25519   # after step 5 creates the user
# add the .pub as a read-only deploy key on GitHub, then re-run setup
```

or use an HTTPS URL with a fine-grained read-only token.

## 5. Provision

```bash
aws ssm start-session --target <instance-id> --region ap-south-1
sudo apt-get update && sudo apt-get install -y git
git clone <repo> /tmp/autopost && cd /tmp/autopost
sudo REPO_URL=<repo url> AWS_REGION=ap-south-1 bash deploy/setup_ec2.sh
```

The script installs Python, fonts (Inter, JetBrains Mono, Noto Color Emoji), creates the
`autopost` user, clones to `/opt/autopost`, builds the venv, installs the bundled Chromium,
sets TZ to Asia/Kolkata, enables unattended-upgrades, adds 2 GB swap on small instances and
installs the systemd units. It ends with a config smoke check that lists which secrets it
could read from SSM.

## 5b. Copy the private content files

`POST_INSTRUCTIONS.md` and `AI & Tech Link Library.md` are deliberately **not in git** (the
repo is public). Copy them into `/opt/autopost/` once, and again whenever you edit them:

```bash
# from your laptop, via a private S3 bucket (no SSH needed):
aws s3 cp POST_INSTRUCTIONS.md "s3://<bucket>/autopost/private/POST_INSTRUCTIONS.md"
aws s3 cp "AI & Tech Link Library.md" "s3://<bucket>/autopost/private/AI & Tech Link Library.md"
# on the server:
sudo -u autopost aws s3 cp "s3://<bucket>/autopost/private/POST_INSTRUCTIONS.md" /opt/autopost/
sudo -u autopost aws s3 cp "s3://<bucket>/autopost/private/AI & Tech Link Library.md" /opt/autopost/
```

(`deploy/iam-policy.json` already allows GetObject on `autopost/*`; or paste the files over a Session
Manager shell.) `setup_ec2.sh` warns if either file is missing.

## 6. Start

```bash
sudo systemctl enable --now autopost-bot.service \
  autopost-draft-tech_news.timer autopost-draft-ai_hacks.timer autopost-draft-smb_ai_tools.timer
systemctl list-timers | grep autopost        # Sun / Wed / Fri 18:00 IST drafts
journalctl -u autopost-bot -f                # bot logs (also publishes at 21:00)
sudo systemctl start autopost-draft@ai_hacks.service   # optional: draft one track now
journalctl -u autopost-draft@ai_hacks -n 100
```

The timers are generated from `tracks:` in config.yaml by
`python -m autopost.schedule systemd` (copies are in `deploy/systemd/` for reference).
The bot must stay running: it publishes approved posts at their 21:00 slot.

In Telegram send `/status`, then `/draft tech_news` to test end to end.

**Done when:** a timer fires at 18:00 IST, the draft arrives on Telegram, you approve it,
and the post goes live at 21:00 from the server.

## 7. Updating

```bash
cd /opt/autopost && sudo -u autopost git pull --ff-only \
  && sudo -u autopost .venv/bin/pip install -q -e . \
  && sudo systemctl restart autopost-bot
```

## 8. Optional extras

- **Logs to CloudWatch:** install the CloudWatch agent and ship the journal for
  `autopost-bot` and `autopost-draft`.
- **AWS Budget alert:** Billing -> Budgets -> monthly cost budget with an email alert.
- **Store images in S3 instead of on the instance:** create a private bucket in
  ap-south-1 (Block Public Access on), replace `YOUR-BUCKET` in `deploy/iam-policy.json`
  and update the role's policy, then in config.yaml set `storage.backend: s3` and
  `storage.s3.bucket: <bucket>`; `git pull` on the server and
  `systemctl restart autopost-bot`. To go back, set `backend: local` (drafts already in S3
  keep working while the bucket permissions remain).
- **Weekly DB backup to S3** (add `s3:PutObject` on your bucket to the role):
  ```bash
  echo '0 3 * * 0 autopost aws s3 cp /opt/autopost/data/autopost.db s3://<bucket>/autopost/autopost-$(date +\%F).db' \
    | sudo tee /etc/cron.d/autopost-backup
  ```
