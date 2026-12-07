#!/usr/bin/env bash
# Запуск и обновление бота на сервере одной командой:  bash deploy.sh
# Токены вводятся в терминале (не отображаются) и сохраняются только в .env с правами 600.
set -euo pipefail
cd "$(dirname "$0")"

command -v docker >/dev/null 2>&1 || { echo "Не найден docker. Установите его (apt install docker.io) и повторите."; exit 1; }

num_or_zero() { case "$1" in ''|*[!0-9]*) echo 0 ;; *) echo "$1" ;; esac; }

ask_secret() { local v; read -r -s -p "$1" v; echo >&2; printf '%s' "$v"; }

if [ ! -f .env ]; then
  echo ">> Первый запуск: настройка (пустое поле = мессенджер не используется)"
  MAXTOKEN="$(ask_secret 'Токен бота MAX (ввод не виден): ')"
  TGTOKEN="$(ask_secret 'Токен бота Telegram от @BotFather (ввод не виден): ')"
  [ -n "$MAXTOKEN$TGTOKEN" ] || { echo "Нужен хотя бы один токен, выход."; exit 1; }
  read -r -p "Ваш числовой id в MAX (узнать командой /myid у бота; пока можно 0) [0]: " MAXADMIN
  read -r -p "Ваш числовой Telegram-id (только число, @userinfobot) [0]: " ADMIN
  MAXADMIN="$(num_or_zero "${MAXADMIN:-}")"; ADMIN="$(num_or_zero "${ADMIN:-}")"
  read -r -p "Ссылка на политику [https://kovcheg-systems.ru/privacy.html]: " POLICY
  POLICY="${POLICY:-https://kovcheg-systems.ru/privacy.html}"
  umask 077
  cat > .env <<EOF
BOT_TOKEN=$TGTOKEN
MAX_BOT_TOKEN=$MAXTOKEN
ADMIN_ID=$ADMIN
MAX_ADMIN_ID=$MAXADMIN
POLICY_URL=$POLICY
TESTERS_URL=
DB_PATH=/data/bot.db
MAX_DB_PATH=/data/bot.db
SMTP_HOST=
SMTP_PORT=465
SMTP_USER=
SMTP_PASSWORD=
MAIL_TO=
MAIL_FROM=
EOF
  chmod 600 .env
  echo ">> .env создан"
elif ! grep -q '^MAX_BOT_TOKEN=' .env; then
  echo ">> В .env нет MAX: добавляем (пустое поле = не добавлять)"
  MAXTOKEN="$(ask_secret 'Токен бота MAX (ввод не виден): ')"
  if [ -n "$MAXTOKEN" ]; then
    read -r -p "Ваш числовой id в MAX (узнать командой /myid; пока можно 0) [0]: " MAXADMIN
    printf 'MAX_BOT_TOKEN=%s\nMAX_ADMIN_ID=%s\nMAX_DB_PATH=/data/bot.db\n' "$MAXTOKEN" "$(num_or_zero "${MAXADMIN:-}")" >> .env
    chmod 600 .env
    echo ">> MAX добавлен в .env"
  fi
fi

echo ">> Сборка"
docker build -q -t kovcheg-bot .
docker rm -f kovcheg-bot >/dev/null 2>&1 || true
docker run -d --name kovcheg-bot --restart=always --env-file .env -v kovcheg-data:/data kovcheg-bot >/dev/null
sleep 4
echo ">> Статус:"; docker ps --filter name=kovcheg-bot --format '{{.Names}} {{.Status}}'
echo ">> Журнал (токены в нём не печатаются):"; docker logs --tail 8 kovcheg-bot 2>&1 | cut -c1-160
