# Microsoft 365 Copilot Agent Builder の公式仕様と高スター参照知見

確認日: 2026年12月4日

本リポジトリは **Microsoft 365 Copilot の Agent Builder（宣言型エージェント）** を対象にしています（Copilot Studio の独自オーケストレーションや外部ローコードアクション構築ではありません）。設計にあたっては、Microsoft Learn の最新公式ドキュメント（2026年11月更新）および GitHub 上で 10,000 スター以上を獲得している Copilot Agent / Agent Skills 関連リポジトリの設計知見を統合しました。

> **現在の検証状態**: ローカル環境での静的検証（`build_and_validate.py --check` および単体テスト）のみ完了しています。実 Microsoft 365 テナントでの Agent Builder 取り込み・自動発火・Purview IB・Prompt Shields の E2E 動作は **未実行** です。

## 1. Microsoft Learn 公式仕様と設計への反映

### 3要素の責務分離（Instructions / Skills / Knowledge）

| 要素 | Agent Builder 公式制限（2026-11時点） | この構成での役割と設計判断 |
| --- | --- | --- |
| **Name / Description** | Name 最大 30 文字 / Description 最大 1,000 文字 | [agent-profile.md](../instructions/agent-profile.md) に固定。オーケストレーターが役割を誤認しない文言に整理 |
| **Instructions（指示）** | 最大 **8,000 文字** | 共通目的、7スキルの高水準 `If / Then` ルーティング、推論深度誘導、XPIA対策、出力契約委譲、自己評価ゲートに集中（上限 8,000 文字以下。実測値は `build_and_validate.py --check` 出力を参照） |
| **Skills（スキル）** | 1エージェント最大 **8 件** / ZIP 最大 50 MB / 単体ファイル最大 25 MB / 全スキル合計最大 350 ファイル / 深度最大 3 / `SKILL.md` 全文 **20,000 文字未満**（`name` 最大 64 文字、`description` 10〜1,024 文字を推奨基準として検証） | 7スキル構成。**必須判定基準と出力契約はすべて各 `SKILL.md` 本体にインライン化**（正典一本化）し、`references/` には記入テンプレートと例示のみを同梱して読込不可時フォールバックを明記 |
| **Knowledge（ナレッジ）** | Embedded files 最大 **20 件**（各 750〜1,000 ページ / 180万文字まで索引化） / SharePoint 最大 **100 件**（20件以下なら全文検索、総計300ページ以下・1ファイル **36,000 文字以下** 推奨） / OneDrive 最大 **50 件** | 汎用リファレンス 3本は **任意アップロードの初期ベースライン** と位置付け。検索精度維持と SharePoint 互換のため **36,000 文字** を本リポジトリ推奨上限とし、Markdown テーブルや命令調表現を排除 |

### Microsoft 公式の重要パターンと制約（一次資料）

1. **XPIA 保護と指示分離**: 指示文を8,000文字上限回避のために SharePoint 等のナレッジへ逃がしてはなりません。ナレッジは信頼済み指示ではなく XPIA 分類器の対象となり、命令風表現は遮断・切り詰めされる場合があります（[Write effective instructions for declarative agents](https://learn.microsoft.com/en-us/plugins/declarative-agent-instructions)）。
2. **公式ベストプラクティスの適用**: 厳密な Markdown 構造（並列＝箇条書き、順序必須＝番号付き、スキル/ツール名はバッククォート、最重要規約は太字）、明示的 `If / Then` 分岐（Pattern 3）、出力契約と除外項目 Exclude（Pattern 4）、最終自己評価ゲート（Pattern 6）、推論深度の制御（Pattern 7）、非標準用語の定義、Few-shot 例を取り入れました（同ドキュメント）。
3. **検索最適化（テーブル除去）**: SharePoint 等のコンテンツはテーブルや特殊書式をパースできないため、`knowledge/*.txt` から Markdown テーブルを完全に排除しました（[Optimize content retrieval](https://learn.microsoft.com/en-us/plugins/optimize-content-retrieval)）。
4. **秘密度ラベルと権限境界**: Embedded files は Microsoft Purview Information Barriers（IB）非対応であり、エージェント利用者全員に内容が共有されます。また、Double Key Encryption（DKE）、ユーザー定義権限、抽出権限無効のファイルは利用不可または作成失敗の原因になるため、チーム機密資料は必ず SharePoint / OneDrive 参照を使います（[Add knowledge sources in Agent Builder](https://learn.microsoft.com/en-us/plugins/agent-builder-add-knowledge)）。
5. **サンドボックス実行の限界**: スキル内スクリプトおよび `Code interpreter` のサンドボックスは外部ネットワーク通信、パッケージ追加、認証付き API 呼び出しを行えません（[Skills in declarative agents](https://learn.microsoft.com/en-us/plugins/declarative-agent-skills)）。そのため、本構成ではチャット上の検証を `部分確認` として実リポジトリ/CI の `実行済み` と厳密に区別しています。

## 2. GitHub 10,000スター以上の参照リポジトリと取り込み設計

2026年12月4日時点で GitHub API によりスター数を確認した主要リポジトリから、Agent Builder（管理された対話型ランタイム）で有効かつ再現性の高い原則のみを抽出し、不要なローカルCLI前提機能は除外しました。

| リポジトリ（スター数） | 参照した中核知見 | 本リポジトリへの反映箇所 | 不採用とした要素と理由 |
| --- | --- | --- | --- |
| `obra/superpowers`（332,338） | **Iron Laws（鉄則）**、証拠先行（`verification-before-completion`）、4フェーズの体系的デバッグ（`systematic-debugging`）、Red-Green 回帰テスト、Red Flags | `agent-instructions.md`（実行の誠実性）、`bug-diagnosis`、`test-design` | ローカル git worktree 自動操作やサブエージェント自動ディスパッチ（Agent Builder にシェル・任意サブエージェント制御がないため） |
| `anthropics/skills`（204,093） | Agent Skills オープン標準、`name` + `description` による自動発見、**Progressive Disclosure**（テンプレート等の `references/` 分離） | 全7スキルの `SKILL.md` + `references/*.md` 構造（必須基準は本体統合＋テンプレート分離） | ローカル Python 評価ランナーへの依存（代わりに静的検証スクリプト `build_and_validate.py` と受け入れ確認表を採用） |
| `github/spec-kit`（153,704） | **Spec-Driven Development（SDD）**、実装前の曖昧さ解消・非目的の固定・検証可能な受け入れ基準の先行定義 | `spec-and-plan` スキルおよび `spec-template.md` | CLI によるテンプレート自動展開やローカルプロジェクト初期化（チャットベース支援に適合させた） |
| `github/awesome-copilot`（41,819） | `SKILL.md` 規約（小文字ハイフン `name`、WHAT / WHEN / キーワード / **NOT FOR** を含む `description`）、重大度4段階レビュー、データフロー追跡型 `security-review`、`test-gap-audit`、ADR | 全7スキルの frontmatter、`code-review`、`security-review`、`technical-design`、`test-design` | VS Code 専用の `.agent.md` `handoffs` やローカル MCP サーバー設定（Agent Builder 非対応のため） |
| `agentsmd/agents.md`（25,842） | 指示の簡潔性、確認・検証コマンドと権限境界の明示 | `agent-instructions.md`（ツール境界と情報不足時の分岐） | リポジトリ直下の CLI エージェント自動読込仕様（Agent Builder は Configure 画面を使用） |
| `github/copilot-cli`（11,501） / `microsoft/copilot-sdk`（10,742） | ターミナル/IDE 実行型エージェントと対話型エージェントの責務境界 | 本ドキュメントの製品棲み分け表・実行誠実性ルール | ターミナル自動実行・SDK 組み込み実装（スコープ外） |

## 3. 製品ごとの使い分けと参照リンク

| 対象製品 | 適した用途 | 本リポジトリとの関係 |
| --- | --- | --- |
| **Microsoft 365 Copilot Agent Builder** | M365 上での設計相談、コードレビュー、仕様整理、テスト設計、SharePoint 連携の社内開発支援 | **本リポジトリの主対象** |
| **Microsoft Copilot Studio** | 外部 API 接続、承認フロー、自律トリガー、独自オーケストレーションの構築 | 本リポジトリでは対象外（Copilot Studio の Skills 機能で同等 `SKILL.md` 形式が使える場合も、本構成は Agent Builder 仕様に最適化） |
| **GitHub Copilot（IDE / CLI）** | ローカル作業ツリーでの直接編集、テスト実行、PR作成 | 実リポジトリ上で変更適用・テスト実行を行う補完手段として併用 |

### 公式ドキュメント一次リンク

- [Build agents with Agent Builder](https://learn.microsoft.com/en-us/plugins/agent-builder-build-agents)
- [Write effective instructions for declarative agents](https://learn.microsoft.com/en-us/plugins/declarative-agent-instructions)
- [Best practices for building declarative agents](https://learn.microsoft.com/en-us/plugins/declarative-agent-best-practices)
- [Skills in declarative agents](https://learn.microsoft.com/en-us/plugins/declarative-agent-skills)
- [Add skills to your declarative agent in Agent Builder](https://learn.microsoft.com/en-us/plugins/agent-builder-add-skills)
- [Add knowledge sources to an agent in Agent Builder](https://learn.microsoft.com/en-us/plugins/agent-builder-add-knowledge)
- [Optimize content retrieval](https://learn.microsoft.com/en-us/plugins/optimize-content-retrieval)
- [GitHub Copilot Agent Mode](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/use-copilot-agents/use-agent-mode)
