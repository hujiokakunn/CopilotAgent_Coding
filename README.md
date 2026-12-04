# Copilot Agent for Coding

**Microsoft 365 Copilot の Agent Builder（宣言型エージェント）** で、要件整理・技術設計・実装・不具合調査・差分レビュー・防御的セキュリティ監査・テスト設計を支援するエージェントを作るための設定一式です。

> 本構成は **Microsoft 365 Copilot Agent Builder** を対象としています（Copilot Studio でローコードフローや外部コネクタを構築する構成ではありません）。製品棲み分けと設計根拠は [調査結果と参照知見](docs/research.md) を参照してください。
>
> **現在の検証状態**: リポジトリ内の静的仕様検証・ZIP構造検証・単体テストのみ完了しています（Microsoft 365 実テナントの Agent Builder 上での E2E 動作、Purview IB、Prompt Shields 検証は **未実行** です）。

## 最小導入ルート（段階的に始める場合）

初めて試す場合は、最初から7スキルすべてを登録せず **Instructions（指示）＋主要 2〜3 スキル（例: `code-implementation`、`bug-diagnosis`、`code-review`）** だけで開始し、運用になじんでから残りのスキルを追加できます。

## Agent Builder に登録する

1. Microsoft 365 Copilot でエージェントを作成し、**Configure（構成）** タブを開きます。
2. [構成プロファイル](instructions/agent-profile.md) に沿って、**Name**（`コーディング支援`）、**Description**、**Model（応答モード: 既定は Auto、難航バグ・設計・監査中心なら Think deeper）**、**Capabilities（Code interpreter は必要に応じオン。オフでも7スキルの中核判定は機能し、オン時は自作の最小検算に限定。Image generator は原則オフ推奨）**、**Suggested prompts（会話スターター 6件）** を設定します。
3. **Instructions（指示）** に [指示の全文](instructions/agent-instructions.md)（上限 8,000 文字、現行の実測文字数は `py -3 -B scripts/build_and_validate.py --check` 出力を参照）を貼り付けます。GitHub 画面からコピーする場合は **Raw** または **Copy raw file** を使って書式崩れを防いでください。
4. **Skills（スキル）** の **Add（追加）** から、下表の ZIP パッケージを1件ずつアップロードします（Agent Builder 上限 8件中 最大 7件を使用）。各スキルは本体 `SKILL.md` だけで完結できる設計になっており、`references/` には記入テンプレートと例示を同梱しています。
5. **Knowledge（ナレッジ）** には [社内ナレッジの登録候補と検索最適化](docs/knowledge-plan.md) に沿って SharePoint・OneDrive の現行資料を追加します。社内資料がまだ整っていない場合のみ、初期ベースライン（**任意アップロード**、Embedded 上限 20件中 3枠）として以下の汎用リファレンス `.txt` 3本を利用できます（社内資料が揃った後は検索希釈や Information Barriers 非対応を避けるため、未登録または社内基準1本への統合を推奨します）。
   - [技術参照](knowledge/engineering-reference.txt)
   - [検証リファレンス](knowledge/verification-reference.txt)
   - [セキュリティ・重大度基準・設計判断リファレンス](knowledge/security-and-architecture-reference.txt)
6. **Try it（試す）** で [受け入れ確認](docs/acceptance-checks.md)（最短スモーク 5項目〜フル確認）を実施し、スキル動作・社内資料の引用・権限境界・XPIA 耐性を確かめます。

| スキル | 主な依頼 | 登録 ZIP | 編集元・補助テンプレート |
| --- | --- | --- | --- |
| 要件整理と計画 | 曖昧な仕様の整理、受け入れ基準、リファクタ計画 | [spec-and-plan.zip](packages/spec-and-plan.zip) | [SKILL.md](skills/spec-and-plan/SKILL.md) / [spec-template.md](skills/spec-and-plan/references/spec-template.md) |
| 技術設計・移行 | API・データ設計、方式比較、ADR、段階移行 | [technical-design.zip](packages/technical-design.zip) | [SKILL.md](skills/technical-design/SKILL.md) / [adr-and-migration-template.md](skills/technical-design/references/adr-and-migration-template.md) |
| 実装と改修 | 仕様確定済みの機能追加・修正・スクリプト作成 | [code-implementation.zip](packages/code-implementation.zip) | [SKILL.md](skills/code-implementation/SKILL.md) / [implementation-checklist.md](skills/code-implementation/references/implementation-checklist.md) |
| 不具合の切り分け | 例外・CI失敗の4フェーズ原因調査、回帰テスト | [bug-diagnosis.zip](packages/bug-diagnosis.zip) | [SKILL.md](skills/bug-diagnosis/SKILL.md) / [root-cause-checklist.md](skills/bug-diagnosis/references/root-cause-checklist.md) |
| 差分レビュー | PR・差分の不具合・境界値・互換性・回帰の指摘 | [code-review.zip](packages/code-review.zip) | [SKILL.md](skills/code-review/SKILL.md) / [review-rubric.md](skills/code-review/references/review-rubric.md) |
| 防御的セキュリティ監査 | データフロー追跡による脆弱性監査、認可・XPIA確認 | [security-review.zip](packages/security-review.zip) | [SKILL.md](skills/security-review/SKILL.md) / [owasp-audit-checklist.md](skills/security-review/references/owasp-audit-checklist.md) |
| テスト設計・監査 | テスト設計、Red-Green回帰、テスト不足監査 | [test-design.zip](packages/test-design.zip) | [SKILL.md](skills/test-design/SKILL.md) / [test-matrix-template.md](skills/test-design/references/test-matrix-template.md) |

※ スキル欄が表示されないテナントでは、Microsoft Purview Information Barriers（IB）等の管理制限がかかっている場合があります。管理者に提供状況を確認してください。**スキル未登録状態で先に試す場合は 7スキルの専門手順は働かないため、検証対象は「基本応答・非発火・ナレッジ参照・XPIA・秘密保護・未実行誠実性（[受け入れ確認](docs/acceptance-checks.md) の S3〜S5 および F6〜F11 相当）」に限られます。**

## 設定を更新して検証する

指示・スキル・ナレッジをチームに合わせて編集したら、リポジトリ直下で次を実行して全 ZIP の再生成と Agent Builder 公式制限・リンク整合・ZIP 同期一致を機械検証します。

```powershell
py -3 -B scripts/build_and_validate.py
py -3 -B -m unittest discover -s tests -v
```

ZIP を書き換えずに検証のみ実行する場合は `--check` を付けて実行します（元ファイルと ZIP 内ファイルの SHA-256 一致も検査します）。

```powershell
py -3 -B scripts/build_and_validate.py --check
```

- **Agent Builder 側への反映**: 更新後は、変更した `packages/<skill>.zip` を Agent Builder の **Skills** で該当スキルと差し替え（または削除→再追加）、指示文を変えた場合は **Instructions** を上書き保存してから公開更新してください。
- Windows 標準の `Compress-Archive` はサブディレクトリ（`references/`）を含むと ZIP 内のパス区切りが `\` になるため、必ず上記 Python スクリプトで POSIX `/` 区切りの決定的 ZIP を生成してください。

## 開発者（利用者）向けガイド

チームへ共有済みのエージェントを使う開発者は、次の3点を意識すると安全かつ1回のやり取りで高精度な回答を得られます。

1. **できること／できないこと**: 設計・コード案・レビュー指摘・テスト設計は生成できますが、このエージェント単体では手元のローカルリポジトリ編集、実プロジェクトのテスト実行、`git push`、デプロイは行えません。提案された変更やテストは必ず手元や CI で実行確認してください。
2. **1回で精度を上げる最小貼付セット**: 「やりたいこと（新規実装／調査／レビュー等）」「言語・主要ライブラリのバージョン」「対象コード・差分・エラー抜粋（前後の呼び出し箇所を含む最小範囲）」をまとめて渡すと往復が減ります。
3. **送信前のマスク必須対象**: `Authorization` ヘッダ、APIキー、接続文字列、セッショントークン、顧客の個人情報（氏名・メール・電話番号・実ID）、本番機密値は、チャット欄へ貼り付ける前に必ず `***` や架空値へ置き換えてください。
