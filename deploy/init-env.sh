#!/usr/bin/env bash
# Create .env.prod with fresh random secrets. Prints no secret values.
#   usage: deploy/init-env.sh your.domain.example
set -euo pipefail
cd "$(dirname "$0")/.."
domain="${1:?usage: deploy/init-env.sh <domain>}"
if [[ ! "$domain" =~ ^[A-Za-z0-9.-]+$ ]]; then echo "invalid domain" >&2; exit 1; fi
if [[ -e .env.prod ]]; then echo ".env.prod already exists; not overwriting" >&2; exit 1; fi
rand() { python3 -c "import secrets; print(secrets.token_urlsafe($1))"; }
key32() { python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
# Plain assignments so a failure stops the script (set -e), then check every value.
secret=$(rand 48); dbpass=$(rand 32); backupkey=$(key32); secretskey=$(key32)
for v in "$secret" "$dbpass" "$backupkey" "$secretskey"; do
  [[ ${#v} -ge 40 ]] || { echo "secret generation failed" >&2; exit 1; }
done
umask 077
sed -e "s/__DOMAIN__/${domain}/g" \
    -e "s|__RANDOM_SECRET__|${secret}|" \
    -e "s|__RANDOM_DBPASS__|${dbpass}|" \
    -e "s|__RANDOM_BACKUPKEY__|${backupkey}|" \
    -e "s|__RANDOM_SECRETSKEY__|${secretskey}|" \
    deploy/env.prod.example > .env.prod.tmp
if grep -q "__RANDOM_\|__DOMAIN__" .env.prod.tmp; then rm -f .env.prod.tmp; echo "template not filled" >&2; exit 1; fi
mv .env.prod.tmp .env.prod
chmod 600 .env.prod
mkdir -p backups && chmod 700 backups
echo "Created .env.prod for ${domain} (permissions 600)."
echo "Next: copy ULTRON_BACKUP_KEY to your password manager:  grep ULTRON_BACKUP_KEY .env.prod"
echo "Then fill SMTP / Groq / Google values with:  nano .env.prod"
