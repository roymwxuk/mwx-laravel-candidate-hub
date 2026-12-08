# 開発・運用

[← README](../README.md) ・ [English](development-en.md)

## 抽出エンジンの設定

抽出サービス（`extractor/`）は `EXTRACTOR_PROVIDER` で抽出エンジンを切り替えます。Laravel側は変更不要です。

| `EXTRACTOR_PROVIDER` | 内容 |
| --- | --- |
| `mock`（デフォルト） | ルールベース抽出。APIキー不要（デモ・テスト用、LLMの比較用ベースライン） |
| `azure_openai` | Azure OpenAIのStructured Outputs。デフォルトのモデルは gpt-4.1 |
| `claude` | Microsoft Foundry上のClaude。デフォルトは claude-haiku-5-5。任意の比較用 |

### Azure OpenAI

```bash
EXTRACTOR_PROVIDER=azure_openai \
AZURE_OPENAI_ENDPOINT=https://<resource>.cognitiveservices.azure.com/ \
AZURE_OPENAI_API_KEY=... \
AZURE_OPENAI_DEPLOYMENT=gpt-4.1 \
uvicorn app.main:app --port 8001
```

- エンドポイントはFoundryの**プロジェクト**ではなく**リソース**のURLを指定してください（プロジェクト経由ではgpt-6-lunaが500を返す既知の問題があります）。
- gpt-6-luna などの推論モデルに戻す場合は `AZURE_OPENAI_DEPLOYMENT=gpt-6-luna AZURE_OPENAI_REASONING_EFFORT=low` を指定します（gpt-4.1 は `reasoning.effort` を受け付けないため、未指定なら送りません）。

### Claude（Foundry上のデプロイ）

```bash
pip install -r requirements-claude.txt
EXTRACTOR_PROVIDER=claude \
ANTHROPIC_FOUNDRY_RESOURCE=<resource> \
ANTHROPIC_FOUNDRY_API_KEY=... \
CLAUDE_DEPLOYMENT=claude-haiku-5-5 \
uvicorn app.main:app --port 8001
```

推論の深さは `CLAUDE_EFFORT`（デフォルト `low`）で指定します。

### 抽出精度のベンチマーク

APIを呼ぶため課金されます。モデルやプロンプトを変えたときに実行します。結果のグラフと判断は [ADR 0001](adr/0001-extractor-model-gpt-4.1.md#結果のまとめ) を参照。

```bash
cd extractor
python scripts/eval_extractors.py --providers mock azure_openai:gpt-4.1 claude:claude-haiku-5-5@low --runs 3
```

## テスト

```bash
php artisan test                      # Laravel（Feature / Unit）
cd extractor && pytest                # Extractor
```

- 抽出サービスは `Http::fake()` でHTTP層をフェイクし、実際の `HttpResumeExtractor` とサニタイズ処理をテストしています。
- `ExtractorContractTest` は実際のExtractorを起動してLaravel ↔ Python間の契約を検証します（CIでは自動実行、ローカルでは `EXTRACTOR_INTEGRATION_URL` を設定した場合のみ）。
- CI（GitHub Actions）：Laravelテスト（PHP 8.3 / 8.4）、Extractorテスト、Docker Composeのスモークテスト、コンテナイメージのビルド。

## コンテナイメージ（ECR）

CIはPRごとに2つのイメージ（`app` / `extractor`）をビルドし、`master` へのプッシュ時に `982081071264.dkr.ecr.us-west-2.amazonaws.com/mwx-candidate-hub` に公開します。Laravelには `<コミットSHA>` と `latest`、extractorには `extractor-<コミットSHA>` と `extractor-latest` を付けます。認証にはGitHub OIDCを使用します。

リポジトリ変数 `AWS_ROLE_ARN` が未設定の間はビルドのみ行います。プッシュを有効にするには：

1. IAMにGitHubのOIDCプロバイダ（`token.actions.githubusercontent.com`）を追加
2. IAMロールの信頼ポリシーで `repo:roymwxuk/mwx-laravel-candidate-hub:ref:refs/heads/master` を許可し、`ecr:GetAuthorizationToken` と `arn:aws:ecr:us-west-2:982081071264:repository/mwx-candidate-hub` へのプッシュ権限を付与
3. GitHubのリポジトリ変数 `AWS_ROLE_ARN` にそのIAMロールのARNを設定
