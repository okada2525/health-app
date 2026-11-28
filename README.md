# 体調管理アプリ

[![test](https://github.com/okada2525/health-app/actions/workflows/test.yml/badge.svg)](https://github.com/okada2525/health-app/actions/workflows/test.yml)

毎日の体温・体重・身長・気分を記録し、統計とグラフで振り返れるWebアプリです。
IDとパスワードでログインでき、記録はユーザーごとに分かれます。

![メイン画面](docs/images/main.png)

<img src="docs/images/login.png" alt="ログイン画面" width="360">

## 主な機能

- **ログイン**：新規登録・ログイン・ログアウト。ログイン状態は7日間保持
- **記録**：体温・体重・身長・気分（5段階）・メモを1日1件保存。同じ日はあとから上書き・削除できる
- **統計**：期間内の件数・平均・分散（不偏分散）・標準偏差・最小・最大。BMIは体重と身長から自動計算
- **グラフ**：体温・体重・気分・身長の推移を折れ線グラフで表示
- **期間の切替**：7日 / 30日 / 90日 / 1年 / 全期間
- **CSV書き出し**：Excelで文字化けしないBOM付きUTF-8
- **ダークモード**：OSの設定に合わせて自動で切り替え

## 使用技術

| 分野 | 技術 |
|---|---|
| バックエンド | Python 3 / [FastAPI](https://fastapi.tiangolo.com/) / Uvicorn / Pydantic |
| データベース | SQLite / PostgreSQL（環境変数で切り替え） / psycopg 3 |
| フロントエンド | HTML / CSS / JavaScript（フレームワークなし） / [Chart.js](https://www.chartjs.org/) |
| 認証 | 自作（scrypt によるパスワードハッシュ、Cookie セッション） |
| テスト・CI | pytest / GitHub Actions |
| コンテナ | Docker / Docker Compose |

外部のライブラリは FastAPI・Uvicorn・psycopg だけで、Chart.js も同梱しているため、インターネットに接続しなくても動きます。

## 構成

```mermaid
flowchart LR
    B["ブラウザ<br>HTML / CSS / JavaScript<br>Chart.js"]
    A["FastAPI<br>app/main.py<br>app/auth.py"]
    D[("SQLite または PostgreSQL<br>DATABASE_URL で切り替え")]
    B -- "fetch（JSON）<br>Cookie でログイン状態を送る" --> A
    A -- "SQL" --> D
```

画面はHTMLで枠だけを用意し、JavaScriptがAPIからJSONでデータを取ってきて、表やグラフを組み立てます。

### データベース設計

```mermaid
erDiagram
    users ||--o{ sessions : "ログイン中"
    users ||--o{ records : "記録する"
    users {
        INTEGER id PK
        TEXT username "一意・大文字小文字を区別しない"
        TEXT password_hash "scrypt"
    }
    sessions {
        TEXT token_hash PK "SHA-256"
        INTEGER user_id FK
        TEXT expires_at
    }
    records {
        INTEGER id PK
        INTEGER user_id FK
        TEXT date "user_id と組で一意"
        REAL temperature "30〜45"
        REAL weight "1〜500"
        REAL height "30〜300"
        INTEGER mood "1〜5"
        TEXT note
    }
```

## 工夫した点

### セキュリティ

- **パスワードはハッシュ値だけを保存**：Python標準の `hashlib.scrypt` を使い、ユーザーごとにランダムなソルトを付けています。DBが漏れても、パスワードはすぐには分かりません
- **セッションの合言葉もハッシュ化して保存**：DBを見られても、Cookie を偽造してなりすますことはできません
- **Cookie は `HttpOnly` と `SameSite=Lax`**：JavaScript から読めず、他のサイトからの勝手な操作（CSRF）も防ぎます
- **タイミング攻撃への対策**：比較には `hmac.compare_digest` を使っています。存在しないIDでもダミーで照合し、応答時間から登録済みのIDを推測されないようにしています
- **あいまいなエラーメッセージ**：ログイン失敗時は「IDまたはパスワードが違います」とだけ返します
- **SQLインジェクション対策**：SQLはすべてプレースホルダ（`?`）で値を渡しています
- **招待コード**：環境変数 `SIGNUP_CODE` を設定すると、招待コードを知っている人だけが新規登録できます
- **ログイン失敗の回数制限**：同じ接続元から同じIDで5回失敗すると、15分間ログインを受け付けません（パスワードの総当たり対策）
- **公開時の設定**：`COOKIE_SECURE=1` で Cookie に `Secure` を付けて HTTPS のときだけ送り、HSTS で以後の接続を HTTPS に固定します
- **セキュリティヘッダー**：`X-Frame-Options`（他サイトの枠の中に表示させない）などを付けています

### データの扱い

- **ユーザーごとのデータ分離**：すべてのSQLに `user_id = ?` の条件を付けています。`user_id` は画面から受け取らず、Cookie から特定したものだけを使うので、他人の記録は見ることも消すこともできません
- **入力チェックを3か所で**：画面（HTMLの `min` / `max`）、API（Pydantic）、DB（`CHECK` 制約）で同じ範囲をチェックしています
- **UPSERT で保存**：`INSERT ... ON CONFLICT DO UPDATE` で、新規作成と上書きを1つのSQLで行います
- **マイグレーション**：ログイン機能を入れる前の古いDBを起動時に自動で新しい形へ作り直し、既存の記録を引き継ぎます

## 使い方

macOS と Python 3 で動作を確認しています。

```bash
git clone https://github.com/okada2525/health-app.git
cd health-app
./run.sh
```

初回だけ仮想環境（`.venv`）を作って FastAPI と Uvicorn をインストールします。
起動するとブラウザで http://127.0.0.1:8000 が開くので、「新規登録」からアカウントを作ってください。停止は `Ctrl+C` です。

データは SQLite のファイル `data/health.db` に保存されます。バックアップはこのファイルをコピーするだけです。

### Docker で動かす場合（アプリ ＋ PostgreSQL）

```bash
cp .env.example .env     # .env の POSTGRES_PASSWORD を長いランダムな文字列に書き換える
docker-compose up -d     # ビルドして起動（http://127.0.0.1:8000）
docker-compose down      # 停止（データは残る）
```

- アプリのコンテナと PostgreSQL のコンテナが一緒に起動します。DB が使える状態になってからアプリが起動します
- データは名前付きボリューム `pg-data` に保存され、コンテナを作り直しても消えません（`docker-compose down -v` で削除）
- PostgreSQL はアプリのコンテナからだけ使え、Mac や外から直接はつながりません
- パスワードは `.env` に書き、Git には含めません
- アプリは root ではない専用ユーザーで動きます

### データベースの切り替え

環境変数 `DATABASE_URL` で使うDBが決まります。アプリのSQLはどちらでも動く書き方にそろえています。

| `DATABASE_URL` | 使うDB | 主な用途 |
|---|---|---|
| なし | SQLite（`HEALTH_DB_PATH`、既定は `data/health.db`） | `run.sh` での手軽な利用 |
| `postgresql://ユーザー:パスワード@ホスト:5432/DB名` | PostgreSQL | Docker、クラウド |

### 共通

- `127.0.0.1` でだけ待ち受けるので、ほかの端末からはアクセスできません
- APIの一覧は http://127.0.0.1:8000/docs で確認・実行できます

### クラウドで動かす場合（Render + Neon）

アプリは [Render](https://render.com/) の無料プラン、データベースは [Neon](https://neon.tech/) の無料プラン（PostgreSQL）で動かせます。
`render.yaml`（Blueprint）に設定をまとめています。

1. Neon でプロジェクトを作り（リージョンは Singapore）、接続文字列（`postgresql://...?sslmode=require`）をコピーする
2. Render で **New → Blueprint** を選び、このリポジトリをつなぐ
3. 画面の案内に従い、`DATABASE_URL`（Neon の接続文字列）と `SIGNUP_CODE`（招待コード）を入力する

以後は main が更新されるたびに自動でデプロイされます。無料プランなので、15分アクセスがないとスリープし、次のアクセスで起動するまで1分ほどかかります。

## テスト

pytest で自動テストを用意しています（SQLite で77件、PostgreSQL では専用の5件を加えて82件）。

```bash
./.venv/bin/pip install -r requirements-dev.txt
./.venv/bin/python -m pytest                                   # SQLite で実行
TEST_DATABASE_URL=postgresql://... ./.venv/bin/python -m pytest  # PostgreSQL で実行
```

テスト用のDBで本物のサーバーを起動し、HTTPでAPIを呼んで確かめます。本番のデータには触れません。

PRの作成時と main の更新時には、GitHub Actions が次の3種類を自動で実行します（`.github/workflows/test.yml`）。

| ジョブ | 内容 |
|---|---|
| `pytest` | SQLite で、Python 3.12 / 3.13 / 3.14 のテスト |
| `pytest-postgres` | PostgreSQL のコンテナを用意して、同じテスト＋PostgreSQL 専用のテスト |
| `docker` | `docker compose` でアプリと PostgreSQL を起動し、新規登録・記録の保存・作り直し後のデータ保持を確認 |

| ファイル | 確かめていること |
|---|---|
| `tests/test_auth.py` | 新規登録・ログイン・ログアウト、未ログインでAPIを使えないこと、Cookieの設定 |
| `tests/test_records.py` | 記録の保存・上書き・削除、入力チェック、他人の記録を見たり消したりできないこと |
| `tests/test_stats.py` | 平均・不偏分散などの計算、CSV書き出し |
| `tests/test_internals.py` | パスワードのハッシュ化、古いDBからのマイグレーション |
| `tests/test_postgres.py` | PostgreSQL での初期化、大文字小文字を区別しないIDの一意制約、小数の精度 |
| `tests/test_security.py` | 招待コード、ログイン失敗の回数制限、Cookie の Secure、セキュリティヘッダー、死活監視 |

## API

| メソッド | パス | 説明 |
|---|---|---|
| POST | `/api/auth/signup` | 新規登録してログイン |
| POST | `/api/auth/login` | ログイン |
| POST | `/api/auth/logout` | ログアウト |
| GET | `/api/auth/me` | ログイン中のユーザー |
| GET | `/api/records?start=&end=` | 期間内の記録一覧 |
| GET / PUT / DELETE | `/api/records/{YYYY-MM-DD}` | 1日分の取得・保存（上書き）・削除 |
| GET | `/api/stats?start=&end=` | 件数・平均・分散・標準偏差・最小・最大 |
| GET | `/api/export.csv` | 全記録をCSVで書き出し |
| GET | `/api/auth/config` | 新規登録に招待コードが必要か |
| GET | `/healthz` | アプリとDBが動いているか（死活監視用） |

`/api/auth/*` の新規登録・ログイン・ログアウト以外は、ログインが必要です。

## ディレクトリ構成

```
health-app/
├── run.sh              起動スクリプト
├── Dockerfile          コンテナイメージの設計図
├── compose.yaml        Docker での起動設定（アプリ ＋ PostgreSQL）
├── .env.example        パスワードなどの設定の見本（コピーして .env を作る）
├── render.yaml         Render へのデプロイ設定（Blueprint）
├── requirements.txt
├── app/
│   ├── main.py         API（記録・統計・CSV・ログイン）
│   ├── auth.py         パスワードのハッシュ化、セッション管理
│   └── db.py           テーブル定義、マイグレーション、DB接続
├── static/
│   ├── index.html      メイン画面
│   ├── app.js
│   ├── login.html      ログイン画面
│   ├── login.js
│   ├── style.css
│   └── vendor/         Chart.js
├── tests/              自動テスト（pytest）
└── data/               データベース（Git管理外）
```

## 今後の予定

- [x] 記録・統計・グラフ・CSV書き出し
- [x] ログイン機能とユーザーごとのデータ分離
- [x] Git / GitHub での管理
- [x] pytest による自動テスト
- [x] GitHub Actions でテストを自動実行（CI）
- [x] Docker でコンテナ化
- [x] PostgreSQL への対応（SQLite と切り替え可能）
- [ ] クラウドへのデプロイ
- [ ] Webプッシュによるリマインダー通知

## 開発について

クラウドサービスの開発を学ぶために、Webアプリの基本（DB・API・画面・認証）を一通り自分で作る目的で制作しました。
AIコーディングアシスタント（Claude Code）と対話しながら、設計の検討・実装・コードの解説を受けて進めています。

スクリーンショットはデモ用の架空のデータです。

## ライセンス

同梱の Chart.js は MIT License です（`static/vendor/chart.js.LICENSE.md`）。
