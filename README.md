# Candidate Hub

**デモ：** <https://candidate-hub.demo.roymwxuk.uk/>（[デモアカウント](#デモアカウントパスワード-password)）

![履歴書PDFをアップロードし、AIの下書きを確認するデモ](docs/demo.gif)

半構造化された日本語の履歴書・職務経歴書（PDF）をLLMで解析し、入力フォームを自動入力するLaravelアプリです。
AIの出力はあくまで下書きとして扱い、検証したうえで、必ず人が原本と見比べて確認・修正してから登録します。
登録されたデータは、そのまま採用選考のワークフロー（選考ステージ・面接官アサイン・監査ログ）に引き継がれます。

[English](README-en.md)

![CI](https://github.com/roymwxuk/mwx-laravel-candidate-hub/actions/workflows/ci.yml/badge.svg)

## なぜこのテーマか

日本の履歴書・職務経歴書は、ある程度決まった書式がありながら、項目の並びや書き方は人によってばらばらです。人事担当者がそれを手で入力し直す作業は、採用の現場で実際に負担になっています。一方で、AIに完全自動で登録させるのは誤りが混入するリスクが高いため、「AIが下書きを作り、人が確認して確定する」形にしました。

## 主な機能

**履歴書の自動入力（中心機能）**

| 機能 | 内容 |
| --- | --- |
| AI抽出 | PDFアップロード → キューでジョブ実行 → 抽出サービス（ルールベース／Azure OpenAI）が構造化JSONを返す |
| 確認・修正画面 | 左に原本PDF、右に自動入力済みのフォーム。不正な項目は警告として表示し、人が修正してから確定 |
| 精度の記録 | 確定時に、人がAIの下書きから修正した項目（`corrected_fields`）を記録 |
| 採用ページ（公開） | ログイン不要の求人一覧・募集要項・応募フォーム（`/jobs`）。応募者が履歴書をアップロードするとフォームに自動入力され、**応募者本人が確認・修正してから送信**する。応募職種が付いた状態で書類選考に入る。個人情報の取り扱いへの同意必須、IPごとの回数制限あり |

**登録後の採用ワークフロー**

| 機能 | 内容 |
| --- | --- |
| 選考管理 | ステージ遷移ルールを強制（飛び級・途中の差し戻し・内定後の変更は不可。不採用からは確認ダイアログを経て書類選考に戻して再選考できる） |
| 権限管理 | 管理者／人事担当／面接官。面接官はアサインされた候補者のみ閲覧可、履歴書原本は閲覧不可 |
| 監査ログ | ステージ変更・面接官アサイン・AI下書きからの修正項目を記録 |
| ユーザー管理 | 社内ツールのため自己登録なし。管理者がアカウントを発行 |

## アーキテクチャ

```mermaid
flowchart LR
    U[人事担当] -->|PDFアップロード| L[Laravel app]
    L -->|ジョブ投入| Q[(Queue)]
    Q --> J[ExtractResumeJob]
    J -->|multipart + X-Internal-Token| X[Extractor<br/>Python / FastAPI]
    X -->|mock / Azure OpenAI / Claude| X
    J -->|検証・サニタイズ済みの下書き| DB[(DB)]
    U -->|確認・修正して登録| L
    L -->|候補者・職歴・監査ログ| DB
```

- **Laravel**：ドメインの中心。候補者・選考ステージ・権限・監査ログ・人による確認フローを担当。
- **Extractor（`./extractor`）**：PDF → 構造化JSONだけを行うステートレスなマイクロサービス。ファイルや結果は保存しない。抽出エンジン（ルールベース／Azure OpenAI gpt-6-luna／Claude）は `EXTRACTOR_PROVIDER` で切り替え。
- Laravel側は `ResumeExtractor` インターフェースにのみ依存しているため、抽出エンジンの差し替えはドメインコードに影響しません。

## ドキュメント

- [設計](docs/design.md)：データモデルと設計上の判断（検証の3層、リトライ方針、個人情報、非同期処理など）
- [開発・運用](docs/development.md)：抽出エンジンの設定、ベンチマーク、テスト、コンテナイメージ（ECR）
- [ADR 0001](docs/adr/0001-extractor-model-gpt-4.1.md)：抽出モデルのベンチマーク（gpt-6-luna ／ gpt-4.1 ／ Claude Haiku の比較。現在のデフォルトは gpt-6-luna）（[ベンチマーク結果のグラフ](docs/adr/0001-extractor-model-gpt-4.1.md#結果のまとめ)）

## セットアップ

### Docker（推奨）

```bash
docker compose up --build
# http://localhost:8000
```

### ローカル

```bash
composer setup                 # composer install / .env / key:generate / migrate / npm build
php artisan db:seed            # デモデータ
php artisan serve              # http://localhost:8000
php artisan queue:work         # 別ターミナル：抽出ジョブ用ワーカー

cd extractor
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
EXTRACTOR_TOKEN=local-dev-token uvicorn app.main:app --port 8001
```

デフォルトはルールベース抽出（APIキー不要）です。Azure OpenAI や Claude で抽出する場合は [開発・運用](docs/development.md#抽出エンジンの設定) を参照してください。

### デモアカウント（パスワード: `password`）

| メール | 権限 |
| --- | --- |
| hr@example.com | 人事担当 |

<!-- Not tested yet: move these rows back into the table to show them again (also in resources/views/auth/login.blade.php)
| admin@example.com | 管理者 |
| interviewer@example.com | 面接官（2名の候補者にアサイン済み） |
-->

サンプル（架空の人物）：`extractor/tests/fixtures/sample_resume.pdf`（履歴書）、`extractor/tests/fixtures/career_sheet.pdf`（記入済みキャリアシート）

デモ中に追加・変更したデータは、ダッシュボードの「デモデータをリセット」ボタン（管理者・人事担当のみ）または `php artisan demo:reset` で初期状態に戻せます。`DEMO_MODE=true` のときだけ有効です。

## テスト

```bash
php artisan test                      # Laravel（Feature / Unit）
cd extractor && pytest                # Extractor
```

テスト方針とCIの内容は [開発・運用](docs/development.md#テスト) を参照してください。

## 今後の改善案

- 画像のみのPDF（スキャン）向けOCR
- 抽出エンジンごとの精度ダッシュボード（`corrected_fields` の集計）
- 面接評価シートの入力と集計
- 本番向け構成（MySQL、Redisキュー、S3互換ストレージ、Horizon）

## AIの活用について

本リポジトリは、Laravelの習得を兼ねて2026年11月に作成しました（普段の業務はNode.js / Go が中心です）。
実装には Claude Code を活用しましたが、設計判断（データモデル、確認フロー、検証方針、権限設計）は自分で行い、動作はテスト・CI・実際の操作で確認しています。
