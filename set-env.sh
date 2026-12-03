#!/usr/bin/env bash
# Меняет одну настройку в .env без показа значения на экране:  bash set-env.sh MAX_BOT_TOKEN
# После этого перезапустите бота:  bash deploy.sh
set -euo pipefail
cd "$(dirname "$0")"
KEY="${1:?Укажите имя настройки, например MAX_BOT_TOKEN}"
[[ "$KEY" =~ ^[A-Z_]+$ ]] || { echo "Имя должно состоять из заглавных букв и _"; exit 1; }
[ -f .env ] || { echo "Нет .env: сначала bash deploy.sh"; exit 1; }
read -r -s -p "Значение для $KEY (ввод не виден): " VALUE; echo
umask 077
grep -v "^$KEY=" .env > .env.new || true
echo "$KEY=$VALUE" >> .env.new
mv .env.new .env; chmod 600 .env
echo ">> $KEY обновлён. Теперь: bash deploy.sh"
