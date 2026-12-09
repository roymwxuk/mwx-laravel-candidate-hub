# Development and operations

[← README](../README-en.md) · [日本語](development.md)

## Extraction engine settings

The extractor (`extractor/`) picks its engine from `EXTRACTOR_PROVIDER`. Laravel needs no change.

| `EXTRACTOR_PROVIDER` | Description |
| --- | --- |
| `mock` (default) | Rule-based extraction. No API key (for demos and tests, and as a baseline to compare LLMs against) |
| `azure_openai` | Azure OpenAI Structured Outputs. Default model gpt-6-luna (low reasoning) |
| `claude` | Claude on Microsoft Foundry. Default claude-haiku-5-5. Optional, for comparison |

### Azure OpenAI

```bash
EXTRACTOR_PROVIDER=azure_openai \
AZURE_OPENAI_ENDPOINT=https://<resource>.cognitiveservices.azure.com/ \
AZURE_OPENAI_API_KEY=... \
AZURE_OPENAI_DEPLOYMENT=gpt-6-luna \
uvicorn app.main:app --port 8001
```

- Use the Foundry **resource** URL as the endpoint, not the **project** URL (there is a known issue where gpt-6-luna returns 500 through the project endpoint).
- With gpt-6-luna, `low` is sent when `AZURE_OPENAI_REASONING_EFFORT` is unset. Other deployments (e.g. gpt-4.1) get no reasoning effort unless it is set (gpt-4.1 rejects `reasoning.effort`).

### Claude (a deployment on Foundry)

```bash
pip install -r requirements-claude.txt
EXTRACTOR_PROVIDER=claude \
ANTHROPIC_FOUNDRY_RESOURCE=<resource> \
ANTHROPIC_FOUNDRY_API_KEY=... \
CLAUDE_DEPLOYMENT=claude-haiku-5-5 \
uvicorn app.main:app --port 8001
```

Set the reasoning depth with `CLAUDE_EFFORT` (default `low`).

### Accuracy benchmark

Makes billed API calls. Run it when changing the model or the prompt. Charts and the decision are in [ADR 0001](adr/0001-extractor-model-gpt-4.1.md#結果のまとめ) (Japanese).

```bash
cd extractor
python scripts/eval_extractors.py --providers mock azure_openai:gpt-4.1 claude:claude-haiku-5-5@low --runs 3
```

## Tests

```bash
php artisan test                      # Laravel (Feature / Unit)
cd extractor && pytest                # Extractor
```

- The extractor's HTTP layer is faked with `Http::fake()`, so the real `HttpResumeExtractor` and sanitizing logic are tested.
- `ExtractorContractTest` starts the real extractor and checks the Laravel ↔ Python contract (runs automatically in CI; locally only when `EXTRACTOR_INTEGRATION_URL` is set).
- CI (GitHub Actions): Laravel tests (PHP 8.3 / 8.4), extractor tests, a Docker Compose smoke test, and container image builds.

## Container images (ECR)

CI builds two images (`app` / `extractor`) on every PR and, on push to `master`, publishes them to `982081071264.dkr.ecr.us-west-2.amazonaws.com/mwx-candidate-hub`. The Laravel image is tagged `<commit SHA>` and `latest`; the extractor image `extractor-<commit SHA>` and `extractor-latest`. Authentication uses GitHub OIDC.

Until the repository variable `AWS_ROLE_ARN` is set, CI only builds. To enable pushing:

1. Add GitHub's OIDC provider (`token.actions.githubusercontent.com`) in IAM
2. In the IAM role's trust policy allow `repo:roymwxuk/mwx-laravel-candidate-hub:ref:refs/heads/master`, and grant `ecr:GetAuthorizationToken` plus push to `arn:aws:ecr:us-west-2:982081071264:repository/mwx-candidate-hub`
3. Set the GitHub repository variable `AWS_ROLE_ARN` to that role's ARN
