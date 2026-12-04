#!/usr/bin/env bash
# نصب ربات تعطیلی روی VPS (دبیان/اوبونتو)
# اجرا از ریشهٔ پروژه:  bash deploy/install.sh
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/closure-bot}"

if [[ $EUID -ne 0 ]]; then
  echo "لطفاً با sudo اجرا کنید: sudo bash deploy/install.sh"
  exit 1
fi

echo "▶ نصب پیش‌نیازها…"
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip

echo "▶ انتقال پروژه به $APP_DIR …"
mkdir -p "$APP_DIR"
rsync -a --exclude 'venv' --exclude 'data' --exclude '.git' ./ "$APP_DIR/" 2>/dev/null \
  || cp -r ./. "$APP_DIR/"
mkdir -p "$APP_DIR/data"

echo "▶ ساخت محیط مجازی و نصب پکیج‌ها…"
python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --upgrade pip -q
"$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt" -q

if [[ ! -f "$APP_DIR/.env" ]]; then
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  echo "⚠️  فایل $APP_DIR/.env ساخته شد؛ حتماً BOT_TOKEN و ADMIN_IDS را ویرایش کنید."
fi

echo "▶ نصب سرویس systemd…"
cp "$APP_DIR/deploy/closure-bot.service" /etc/systemd/system/closure-bot.service
systemctl daemon-reload
systemctl enable closure-bot.service

echo ""
echo "✅ نصب انجام شد. مراحل بعد:"
echo "   1) ویرایش تنظیمات:  sudo nano $APP_DIR/.env"
echo "   2) (اختیاری) ساخت سشن مانیتور کانال‌ها:"
echo "        cd $APP_DIR && sudo $APP_DIR/venv/bin/python scripts/tg_login.py"
echo "   3) اجرا:            sudo systemctl start closure-bot"
echo "   4) لاگ‌ها:           sudo journalctl -u closure-bot -f"
