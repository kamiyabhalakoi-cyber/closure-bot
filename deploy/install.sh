#!/usr/bin/env bash
# نصب/به‌روزرسانی ربات روی VPS دبیان/اوبونتو؛ اجرا از ریشهٔ مخزن.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/closure-bot}"

if [[ $EUID -ne 0 ]]; then
  echo "این نصب‌کننده باید با sudo اجرا شود: sudo bash deploy/install.sh"
  exit 1
fi

if [[ ! -f requirements.txt || ! -f app/main.py ]]; then
  echo "مخزن پروژه پیدا نشد. ابتدا کد را روی سرور دریافت کنید و از ریشهٔ مخزن اجرا کنید."
  exit 1
fi

echo "▶ نصب پیش‌نیازهای سیستم…"
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git rsync

echo "▶ انتقال پروژه به $APP_DIR …"
mkdir -p "$APP_DIR"
rsync -a --exclude 'venv' --exclude 'data' --exclude '.git' --exclude '.env' ./ "$APP_DIR/"
mkdir -p "$APP_DIR/data"

echo "▶ ساخت محیط مجازی و نصب کتابخانه‌ها…"
python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --upgrade pip -q
"$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt" -q

ENV_FILE="$APP_DIR/.env"
if [[ ! -f "$ENV_FILE" ]]; then
  cp "$APP_DIR/.env.example" "$ENV_FILE"
fi

# توکن فقط در ترمینال تعاملی و بدون نمایش گرفته می‌شود؛ در سورس/تاریخچهٔ فرمان نمی‌رود.
BOT_TOKEN="${BOT_TOKEN:-}"
if [[ -z "$BOT_TOKEN" ]]; then
  CURRENT_BOT_TOKEN="$(grep '^BOT_TOKEN=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- || true)"
  if [[ -n "$CURRENT_BOT_TOKEN" && "$CURRENT_BOT_TOKEN" != *REPLACE* && "$CURRENT_BOT_TOKEN" != "123456789"* ]]; then
    BOT_TOKEN="$CURRENT_BOT_TOKEN"
  else
    echo "یک توکن تازه از @BotFather لازم است. هنگام تایپ/جای‌گذاری، توکن نمایش داده نمی‌شود."
    read -r -s -p "توکن ربات را اینجا جای‌گذاری کن و Enter بزن: " BOT_TOKEN </dev/tty
    echo
  fi
fi
if [[ ! "$BOT_TOKEN" =~ ^[0-9]+:[A-Za-z0-9_-]+$ ]]; then
  echo "قالب توکن معتبر نیست؛ نصب متوقف شد و سرویس شروع نشد."
  exit 1
fi

# کلید OpenRouter اختیاری است؛ برای فعال‌سازی LLM، کلید تازه را وارد کنید.
OPENROUTER_API_KEY="${OPENROUTER_API_KEY:-}"
if [[ -z "$OPENROUTER_API_KEY" ]]; then
  CURRENT_OR_KEY="$(grep '^OPENROUTER_API_KEY=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- || true)"
  if [[ -n "$CURRENT_OR_KEY" && "$CURRENT_OR_KEY" != "#"* ]]; then
    OPENROUTER_API_KEY="$CURRENT_OR_KEY"
  else
    read -r -s -p "کلید OpenRouter (اختیاری؛ برای رد کردن Enter بزن): " OPENROUTER_API_KEY </dev/tty
    echo
  fi
fi

BOT_TOKEN="$BOT_TOKEN" OPENROUTER_API_KEY="$OPENROUTER_API_KEY" python3 - "$ENV_FILE" <<'PY'
import os
import sys
from pathlib import Path

path = Path(sys.argv[1])
values = {
    "BOT_TOKEN": os.environ["BOT_TOKEN"],
    "OPENROUTER_API_KEY": os.environ.get("OPENROUTER_API_KEY", ""),
}
lines = [line for line in path.read_text(encoding="utf-8").splitlines()
         if not any(line.startswith(f"{key}=") for key in values)]
lines.extend(f"{key}={value}" for key, value in values.items())
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
path.chmod(0o600)
PY

# اعتبارسنجی بدون چاپ یا ارسال توکن
"$APP_DIR/venv/bin/python" - "$ENV_FILE" <<'PY'
import sys
from dotenv import dotenv_values
values = dotenv_values(sys.argv[1])
assert values.get("BOT_TOKEN", "").count(":") == 1
print("✅ تنظیم توکن ربات محلی ذخیره شد؛ مقدار آن نمایش داده نمی‌شود.")
PY

echo "▶ ثبت و راه‌اندازی سرویس…"
cp "$APP_DIR/deploy/closure-bot.service" /etc/systemd/system/closure-bot.service
systemctl daemon-reload
systemctl enable closure-bot.service >/dev/null
if systemctl restart closure-bot.service; then
  echo "✅ درخواست راه‌اندازی ارسال شد. وضعیت سرویس:"
  systemctl --no-pager --full status closure-bot.service || true
else
  echo "⚠️ سرویس شروع نشد؛ لاگ‌ها:"
  journalctl -u closure-bot.service -n 40 --no-pager || true
  exit 1
fi

echo "مشاهدهٔ لاگ زنده: sudo journalctl -u closure-bot -f"
