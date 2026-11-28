# 体調管理アプリのコンテナイメージ
# ビルド: docker build -t health-app .
# 起動:   docker-compose up -d   （compose.yaml を参照）

# 土台にする公式の Python イメージ（slim = 必要最小限の小さい版）
FROM python:3.13-slim

# Python の設定：.pyc を作らない、ログをすぐ出す
# DB はコンテナの外に残せるよう /data に置く
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HEALTH_DB_PATH=/data/health.db

WORKDIR /app

# 先にライブラリだけ入れる（コードを変えてもこの層は再利用されるのでビルドが速い）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# アプリのコード
COPY app/ ./app/
COPY static/ ./static/

# root ではなく専用の一般ユーザーで動かす（乗っ取られたときの被害を小さくする）
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /data \
    && chown appuser:appuser /data
USER appuser

EXPOSE 8000

# 生きているかの確認（slim には curl がないので Python で /healthz を開く。DB への接続も確かめる）
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT', '8000'), timeout=2)"

# コンテナの中では 0.0.0.0 で待ち受ける（外への公開範囲は compose.yaml の ports で絞る）
# ポートはクラウドが環境変数 PORT で指定してくることがあるので、あればそれを使う
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
