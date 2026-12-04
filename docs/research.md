# Microsoft 365 Copilot エージェントの調査

確認日 2026年12月4日

社内の利用者が Copilot の画面で設定する前提で、Microsoft 365 Copilot の Agent Builder を対象にしました。対象の言語やフレームワークは指定されていないため、実装言語に依存しない内容にしています。

## 3要素に入れる内容

| 要素 | 設定する内容 | この構成での役割 |
| --- | --- | --- |
| 指示 | 役割、対象業務、根拠の扱い、権限と実行結果の扱い、出力の基本 | どの依頼でも守る共通ルール |
| スキル | 発動条件が分かる説明、作業手順、完了条件、成果物の形 | 実装、原因調査、レビュー、テスト、設計の手順 |
| ナレッジ | 現行のコーディング規約、プロジェクト情報、API仕様、技術リファレンス | コードや回答を裏付ける、更新・参照可能な事実 |

Microsoft は共通の目的・制約を指示に、再利用する作業手順をスキルに、検索する資料をナレッジに置く設計を案内しています。資料中の指示風の記述には、文書の内容を介したプロンプトインジェクションへの保護が適用される場合があります。たとえば「実行できたことだけを報告する」は指示、「CIのテスト実行コマンドは何か」はナレッジです。[宣言型エージェントの指示](https://learn.microsoft.com/en-us/plugins/declarative-agent-instructions) · [設計のベストプラクティス](https://learn.microsoft.com/en-us/plugins/declarative-agent-best-practices)

## 製品と登録方法

| 対象 | 登録に使う形式・画面 |
| --- | --- |
| Microsoft 365 Copilot Agent Builder | Configure の Instructions は最大8,000文字。Skills はルートに `SKILL.md` がある ZIP をスキルごとに追加し、1エージェントあたり最大8件。ナレッジには `.txt` の埋め込みや、SharePoint・OneDrive への参照を使える |
| Copilot Studio の Microsoft Copilot ハーネス | Build の Skills では、YAML メタデータ付き Markdown または ZIP を追加できる。Knowledge から SharePoint などを追加する。添付形式は環境の画面と Microsoft の案内を確認する |
| GitHub Copilot の IDE エージェントモード | IDE の作業ツリーの変更やターミナルコマンドを伴う開発作業に使う。セットアップは、このリポジトリの Agent Builder 用ファイルとは別の手順になる |

Agent Builder のスキルは、説明で呼び出し条件が伝わるようにします。Microsoft の案内ではスキル ZIP は最大50 MB、説明を含む `SKILL.md` には名前と説明を付け、手順は20,000文字未満です。会社の契約・環境によって使える機能が異なるため、設定画面の Skills の表示と利用可能な機能を確認してください。[Agent Builder の作成](https://learn.microsoft.com/en-us/plugins/agent-builder-build-agents) · [スキルのアップロード](https://learn.microsoft.com/en-us/plugins/agent-builder-add-skills) · [スキルの制限](https://learn.microsoft.com/en-us/plugins/declarative-agent-skills) · [Copilot Studio のスキル](https://learn.microsoft.com/en-us/microsoft-copilot-studio/agents-experience/skills-add-existing) · [Copilot Studio のナレッジ](https://learn.microsoft.com/en-us/microsoft-copilot-studio/agents-experience/microsoft-iq-enable) · [GitHub Copilot のエージェントモード](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/use-copilot-agents/use-agent-mode)

## データと実行環境

- Agent Builder に直接アップロードした埋め込みファイルの内容は、エージェント利用者の回答に使われます。閲覧をチームの権限と連動させたい社内資料には、元の権限や秘密度ラベルが適用される SharePoint・OneDrive の参照を使います。Agent Builder の「指定したソースのみを使用」は指定ソースの優先設定で、一般知識を完全に遮断する設定ではありません。[ソースの追加と共有時の挙動](https://learn.microsoft.com/en-us/plugins/agent-builder-add-knowledge)
- サンドボックスでのコード実行と、実プロジェクトの作業ツリー・CI・本番環境へのアクセスは別です。スキルのスクリプトはネットワーク、パッケージ追加、認証付き通信に制約があります。この構成ではチャットでの開発支援を初期運用とし、スキルに実行スクリプトや接続を追加していません。[スキル実行の制約](https://learn.microsoft.com/en-us/plugins/declarative-agent-skills#script-execution-sandbox) · [コードインタープリター](https://learn.microsoft.com/en-us/plugins/code-interpreter)
