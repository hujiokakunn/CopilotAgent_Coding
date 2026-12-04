# Copilot Agent for Coding

Microsoft 365 Copilot の Agent Builder で、実装・不具合調査・レビュー・テスト・設計を支援するエージェントを作るための設定一式です。会社の言語や開発環境が決まったら、現行のチーム資料をナレッジに追加できます。

## Agent Builder に登録する

1. Microsoft 365 Copilot でエージェントを作成し、**Configure（構成）** を開きます。名前は「コーディング支援」、説明は「対象コードとチーム資料をもとに、実装案、不具合調査、レビュー、テスト設計、技術設計を支援します。」を使えます。
2. **Instructions（指示）** に [指示の全文](instructions/agent-instructions.md) を貼り付けます。
3. **Skills（スキル）** の **Add（追加）** から、下の ZIP を1件ずつアップロードします。GitHub で各 ZIP を開き、Download または Download raw file で保存できます。
4. **Knowledge（ナレッジ）** に [技術参照](knowledge/engineering-reference.txt) と [検証リファレンス](knowledge/verification-reference.txt) の2つの `.txt` をアップロードします。[社内ナレッジの登録候補](docs/knowledge-plan.md) に沿って、権限を管理している SharePoint・OneDrive の現行資料を追加します。
5. **Try it（試す）** で [受け入れ確認](docs/acceptance-checks.md) を実施し、社内資料の回答と共有権限を確かめます。スキル欄が表示されない環境では、会社の管理者に提供状況を確認してください。指示とナレッジの設定は先に試せます。

| スキル | 主な依頼 | 登録 ZIP | 編集元 |
| --- | --- | --- | --- |
| 実装と改修 | 機能追加、コードの修正 | [code-implementation.zip](packages/code-implementation.zip) | [SKILL.md](skills/code-implementation/SKILL.md) |
| 不具合の切り分け | エラーの原因特定、CI の失敗 | [bug-diagnosis.zip](packages/bug-diagnosis.zip) | [SKILL.md](skills/bug-diagnosis/SKILL.md) |
| 差分レビュー | PR・差分の不具合と回帰の指摘 | [code-review.zip](packages/code-review.zip) | [SKILL.md](skills/code-review/SKILL.md) |
| テスト設計 | テストケースの設計、テストコードの追加 | [test-design.zip](packages/test-design.zip) | [SKILL.md](skills/test-design/SKILL.md) |
| 技術設計 | API・データ設計、構成や移行方式の判断 | [technical-design.zip](packages/technical-design.zip) | [SKILL.md](skills/technical-design/SKILL.md) |

Copilot Studio の Microsoft Copilot ハーネスを使う場合は、Build の Skills に同じ ZIP を登録できます。製品ごとの登録形式、権限の扱い、公式資料は [調査結果](docs/research.md) にまとめています。

## 設定を更新する

指示やスキルをチームに合わせて編集する場合は、編集元の Markdown を更新します。スキルを変更したら、リポジトリ直下で次の PowerShell を実行して ZIP を作り直し、Agent Builder で該当スキルを置き換えます。

```powershell
Get-ChildItem -Directory -LiteralPath ./skills | ForEach-Object {
    Compress-Archive -LiteralPath (Join-Path $_.FullName 'SKILL.md') -DestinationPath "./packages/$($_.Name).zip" -Force
}
```
