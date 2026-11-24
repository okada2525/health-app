#!/bin/bash
# 体調管理アプリ 起動スクリプト（このMac内だけで動作します）
set -e
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "初回セットアップ: 仮想環境を作成しています..."
  python3 -m venv .venv
  ./.venv/bin/pip install -q --upgrade pip
  ./.venv/bin/pip install -q -r requirements.txt
fi

PORT="${PORT:-8000}"
echo "起動します → http://127.0.0.1:${PORT}  (停止は Ctrl+C)"
( sleep 1.5 && open "http://127.0.0.1:${PORT}" ) >/dev/null 2>&1 &
# 127.0.0.1 のみで待ち受けるため、他の端末からはアクセスできません
exec ./.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "${PORT}"
