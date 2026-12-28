# 講義資料・演習とOtoNaviの対応表

確認日: 2026-11-28
状態: **資料確認済み・MVP方針4点は合意済み**

## 1. 確認範囲

- 参照チャットに添付されたPDF 7点は、この作業環境からファイル名、ページ数、本文、主要図表を確認できた。
- 2026-11-30に追加された第8回資料の本文とp.33の最終課題条件を確認した。 [講義連絡](https://github.com/MHonda119/special-software-plactice-2026/discussions/39)
- 講義リポジトリ `MHonda119/special-software-plactice-2026` のmain（確認時点 `cfc0451`）を参照した。
- 熊木さんのIssue、PR、作業ブランチもGitHub上で読み取り確認した。
- PDFの本文・図は転載せず、該当箇所とOtoNaviへの適用を要約する。

## 2. 全体対応表

| 回・資料 | 主な根拠ページ | 対応する演習・コード | 講義で明示された要点 | OtoNaviへの適用案 |
| --- | --- | --- | --- | --- |
| 第1回 `01_Orientation.pdf`（27頁） | p.11、14〜17、19〜24 | `README.md` の講義目的・評価・構成 | 開発は抽象的な要望を動くものへ変換する行為。個人課題はコンセプト10、発表10、開発の工夫25、実装25。完璧さより不足を認識し、動くデモを重視 | 評価に直結する「対話で曖昧な希望を絞る」という一本の価値をMVPにし、発展機能は不足点として説明できる形に分ける |
| 第2回 `02_Generative_ai_basic(1).pdf`（50頁） | p.23〜31、36〜49 | `scripts/api_basics/01_helloworld.py`〜`06_react_agent.py`、同`README.md` | API／セルフホスト、会話履歴、トークンとコスト、構造化出力、Function Calling、ReAct、MCP、RAG、Embedding。ReActは判断と外部結果の観測を反復する | LLMは確認質問と検索条件整理に限定し、候補取得・規約表示は検証済みツール結果から行う。費用0円のためローカル優先、外部APIは任意にする |
| 第3回 `3_Git.Github.MCP_Skil(1).pdf`（89頁） | p.5〜37、49〜53、55〜68、69〜87 | `docs/lecture/materials/git-github-ai-workshop.md`、`.github/skills/` | main直接変更を避け、機能ブランチ、Issue、PR、レビューで統合。MCPで外部情報へ接続。Skillsで反復手順を再利用・版管理する | 文書準備も専用ブランチとDraft PRで行う。実装前にIssueを作り、受入条件と検証を付ける。秘密情報や無関係な変更を混ぜない |
| 第4回 `04_AI_Agent_Devlopment.1(1).pdf`（64頁） | p.14、27〜41、43〜46、52〜63 | GitHub MCP、講義Skill群、Design Documentの事例 | Coding Agentは環境、テスト、観測可能性を備えた足場で反復する。仕事を分けてつなぐ。Design Documentを人がレビューし、Issue分解、PR、再レビューへ進む | AIへ一括実装させず、データ許諾、検索、対話、UI、評価を分ける。設計案と事実を文書化し、各Issueを独立にレビュー可能にする |
| 第5回 `05_Backend_basic(1).pdf`（35頁） | p.15〜20、25〜34。特にp.18、27〜30、33 | `backend/core/`、`docs/backend/api/`、`.github/skills/plan-issue`、`create-api-doc` | 現行仕様把握→機能要件→Issue分解→仕様検討→実装・テスト・文書→レビュー・マージ。View肥大化を避け、UseCaseとModelの責務を分ける。Design Doc合意後に仕様書へ進む | 現在は要件とDesign Docの草案まで。合意前にAPI仕様やコードを確定しない。実装時はHTTP、入力検証、UseCase、検索Service、外部Adapterを分離する |
| 第6回 `06_backend_database(1).pdf`（22頁） | p.8〜20。特にp.9、11、15〜19 | `docs/lecture/materials/orm-database-debug-workshop.md`、`backend/core/models.py`、`migrations/`、`datasource_store.py` | 要件に応じてRDBとVector DBを使い分ける。ER図、正規化、ACID、ORM、migrationを扱う。会話はRDB、RAG参照情報はVector DBの例 | 音源メタデータ、規約根拠、会話、比較結果はRDB候補。ChromaDBは意味検索を採用すると決めた段階だけ追加。音源ファイル自体はDBへ保存しない |
| 第7回 `07_backend_usecase(1).pdf`（9頁） | p.3〜8 | `docs/lecture/materials/react-agent-backend-lecture.md`、`react-agent-backend-implementation.md`、`scripts/api_basics/06_react_agent.py` | Viewは通信、Serializerは形式検証、UseCaseは処理順・取得保存・トランザクション・成功失敗、Serviceは共通処理。ReActを既存Agent APIへ組み込む演習 | 推薦UseCaseが会話状態と検索を調整し、Search／License／Question Serviceを呼ぶ。LLMの反復はRunnerへ隔離。失敗時に不完全な履歴を残さない |
| 第8回 `08-frontend-basics.pdf`（34頁） | p.4、15〜20、22〜29、33 | `frontend/README.md`、`frontend/src/main.jsx`、`frontend/src/pages/`、`frontend/src/services/` | UI状態・レスポンシブ・アクセシビリティ・描画性能、TypeScript、Props・State・リスト・Hooks。最終課題はLLMを使うAgentシステム。専用UIを推奨、CodingAgent利用可、クラウド構築は不要 | 第8回の状態設計と型を既存React画面に段階適用する。最終課題ではローカルLLMが実際に音素材探索の処理へ関わる。ルール版での代替を保つ |

## 3. 講義リポジトリの具体的な参照先

### 要件・Issue・仕様駆動

| パス | 今回参照する理由 |
| --- | --- |
| `.github/skills/plan-issue/SKILL.md` | 要件、影響範囲、依存、完了条件、検証、リスク、規模を付けてIssueを分解する形式 |
| `.github/skills/create-api-doc/SKILL.md` | 現行仕様、未実装の提案、確定契約を分ける。API仕様は合意後に作る境界 |
| `.github/skills/commit-step-by-step/SKILL.md` | 一つの変更理由でコミットし、無関係な差分や秘密情報を含めない方針 |
| `.github/skills/report-agent-action/SKILL.md` | 実施・未実施・検証結果を区別して作業記録を残す方針 |

### LLM・Embedding・RAG・ReAct

| パス | OtoNaviでの参照点 |
| --- | --- |
| `scripts/api_basics/02_chat_history.py` | 選好と会話の引き継ぎ方 |
| `scripts/api_basics/03_embedding_and_tokens.py` | 意味検索を採用する場合のEmbeddingと費用・次元の理解 |
| `scripts/api_basics/04_output_control.py` | LLMから検索条件を受け取る場合の構造化出力 |
| `scripts/api_basics/05_rag_basics_tohokubert.py` | 検索結果を回答へ渡す最小RAG。検索精度と生成精度を分けて考える |
| `scripts/api_basics/06_react_agent.py` | 許可済みツールだけを実行し、Action／Observationを反復する原型 |
| `backend/core/rag_runner.py` | ChromaDB検索、引用、検索設定の既存例。意味検索の比較で参照する |

### API・DB・UseCase

| パス | OtoNaviでの参照点 |
| --- | --- |
| `backend/core/views.py` | HTTPの入口と、既存BASIC／RAG分岐の現状 |
| `backend/core/serializers.py` | API入力検証の置き場所 |
| `backend/core/usecases.py` | 会話履歴取得、外部呼出し、保存の順序 |
| `backend/core/models.py` | LLM、Agent、ChatSession、Message、Datasourceの関係 |
| `backend/core/migrations/` | Model変更とmigrationを一緒に版管理する例 |
| `docs/lecture/materials/orm-database-debug-workshop.md` | QuerySet、SQL、ロールバック、ログ、デバッグを観察する演習 |
| `docs/lecture/materials/react-agent-backend-lecture.md` | View／Serializer／UseCase／Runner／Model／Clientの責務表 |
| `docs/lecture/materials/react-agent-backend-implementation.md` | API契約、migration、異常系、単体・APIテストまでの完成例 |

## 4. 熊木さん自身の演習履歴

| 成果 | 確認した内容 | OtoNaviで活かす点 |
| --- | --- | --- |
| Issue #4、Draft PR #8 | Git、GitHub、gh、MCP、Skillsの学習メモ。Issueを参照したブランチとPR | 同じIssue→branch→PRの流れをOtoNaviでも使用する |
| Issue #23、PR #25 | 認証APIを、要件・対象外・受入条件からDesign Doc、API、テスト、文書へ展開 | 要件と検証の対応、対象外を明示する書き方を再利用する |
| Issue #34、branch `34-熊木大翔-react-usecase`、commit `6ea1160` | `REACT_CHAT`、許可ツール、Runner、UseCase、Serializer、migration、APIテストを実装 | OtoNaviの対話を、Runnerと保存UseCaseへ分離する際の本人の既習成果として参照する |

Issue #34のブランチは確認時点でmainへマージ済みとは確認できない。OtoNaviへコードをそのままコピーするのではなく、責務分離とテスト観点を学習成果として活用する。

## 5. 講義の明示事項と今回の提案の境界

### 講義で明示されている

- 個人課題では、講義で学んだ開発手法と動作する実装が評価対象
- Issue、branch、PR、レビューを用いる
- 現行仕様把握、要件、Issue分解、Design Doc、仕様、実装・テスト・文書の順を重視
- RDB、Vector DB、UseCase、Serviceは役割と要件に応じて使い分ける
- ReActでは、モデルが関数を直接実行せず、アプリが許可ツールを実行する
- 最終発表課題はLLMを利用したAgentシステムを実装する。機能は自由で、専用フロントUIを推奨する。CodingAgentは利用でき、クラウドインフラの構築は不要（第8回p.33）

### OtoNaviで合意した適用方針

- 最初の音源集合にOtoLogicのCC BY 4.0素材を少数使う
- カテゴリー／メタデータ検索を先に作り、Embeddingは比較後に採否を判断する
- 講義システムの必要部分だけを土台にする
- ローカルOllamaを基本とし、ルールベースの代替を用意する

### OtoNavi向けの設計案

- LLMを確認質問と条件抽出に限定し、推薦候補と規約は決定的な処理で検証する
- アカウント、クラウド公開、大量データ収集をMVPの対象外にする

## 6. 資料上の注意

- 添付PDFには `Confidential` 表示を含むページがある。リポジトリへPDF、スクリーンショット、長文引用を追加しない。
- 講義リポジトリのコードを取り込む場合はApache-2.0の条件、著作権表示、変更点を確認する。
- 講義日程表と添付ファイル名の「第6回／第7回」の対応には差があるため、本表では添付資料の内容とファイル名を優先して記録した。
