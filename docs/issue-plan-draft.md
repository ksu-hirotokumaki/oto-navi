# OtoNavi Issue分解案

状態: **準備Issue 4件を起票済み・実装Issueは候補**
作成日: 2026-11-28

## 1. 前提

- 2026-11-28にMVPの基本方針4点を確認した。[Draft PR #1](https://github.com/ksu-hirotokumaki/oto-navi/pull/1)を準備段階の文書レビューの入口とする。
- P0-1〜P0-4を準備Issueとして追跡する。M1以降の範囲と順序は、準備Issueのレビュー結果を踏まえて決める。
- 1 Issueは、一つの明確な成果物を持ち、独立してレビュー・検証できる大きさにする。
- L規模はそのまま着手せず、起票時に再分割する。

## 2. Epic候補

| Epic | 目的 | 完了の見方 |
| --- | --- | --- |
| E0 開発準備 | 要件、設計、データ許諾、評価方法を具体化する | 準備Issueの成果物がそろい、MVPの受入条件が確認される |
| E1 ローカルMVP | 固定データで入力→質問→候補→試聴→再推薦→A/B→出典確認を動かす | AC-01〜09の代表シナリオが通る |
| E2 評価・発表 | 比較評価、再現手順、限界、発表材料を整える | AC-10とデモ手順、結果、未達が説明できる |
| E3 発展（任意） | Embedding、外部検索、音響特徴量を必要性に応じて追加する | baselineより改善し、規約・費用・検証が説明できる |

## 3. 準備Issueと実装候補

| ID | GitHub Issue |
| --- | --- |
| P0-1 | [#2 MVPの受入条件と評価方法を整理する](https://github.com/ksu-hirotokumaki/oto-navi/issues/2) |
| P0-2 | [#3 講義コードの再利用範囲とローカル構成を決める](https://github.com/ksu-hirotokumaki/oto-navi/issues/3) |
| P0-3 | [#4 OtoLogicのデモ用音源と利用条件を確認する](https://github.com/ksu-hirotokumaki/oto-navi/issues/4) |
| P0-4 | [#5 試聴・対話・A/B比較の画面ワイヤーを作る](https://github.com/ksu-hirotokumaki/oto-navi/issues/5) |

### P0-1 MVPの受入条件と評価方法を整理する

- 領域／規模: 要件・管理／S
- 依存: なし
- 成果物: `requirements-draft.md`、`decision-log.md`の更新
- 作業: Must／Should、対象外、性能目標、ブラウザ、評価参加者を決める
- 完了条件: 主要未決事項に決定・理由・日付があり、AC-01〜10の採否が明確
- 検証: 文書レビュー。実装・テストはしない
- リスク: 範囲を広げすぎる。Mustは代表シナリオに必要なものへ限定する

### P0-2 講義コードの再利用範囲とローカル構成を決める

- 領域／規模: アーキテクチャ／S
- 依存: P0-1
- 成果物: 参照・取り込み候補、Apache-2.0対応案、ローカル動作の確認項目
- 作業: 部分利用の対象パス、起動条件、Ollamaの性能確認と代替動作を整理する
- 完了条件: 最小構成、対象ファイル、ライセンス対応、代替動作の判断を記録
- 検証: 講義repoの依存・起動・ライセンス・既存テストと、デモ機の条件を照合
- リスク: 実装前に細部を決めすぎる。最初の縦切りに必要な範囲だけ決める

### P0-3 OtoLogicのデモ用音源と利用条件を確認する

- 領域／規模: データ・法務／M
- 依存: P0-1
- 成果物: 候補音源一覧、出典、作者、ライセンス、credit、確認日、除外理由
- 作業: OtoLogic候補を少数選び、各作品ページと共通規約を確認する
- 完了条件: 全候補について取得、ローカル試聴、GitHubへの同梱・再配布を区別し、各判断の根拠と確認日を記録する
- 検証: 二重チェック表。音源・PDF・秘密情報をIssue本文へ添付しない
- リスク: 素材取得と再配布条件の誤認。公開前に再確認する

### P0-4 試聴・対話・A/B比較の画面ワイヤーを作る

- 領域／規模: UI/UX／M
- 依存: P0-1
- 成果物: 開始、探索、A/B、決定状態のワイヤーと操作表
- 作業: 画面数、条件の見せ方、候補カード、エラー、キーボード順序を検討
- 完了条件: 代表シナリオと空・待機・失敗状態を紙または低忠実度UIで追える
- 検証: 利用者レビュー、キーボード操作の机上確認
- リスク: 見た目へ時間を使いすぎる。レイアウトと操作に限定する

### M1 開発環境と最小アプリの土台を作る

- 領域／規模: 横断／M
- 依存: P0-2
- 成果物: Frontend、Backend、RDBの起動、health、設定例、test／lint入口
- 作業候補: React、Django REST Framework、DB、Dockerの必要部分を整える
- 完了条件: 新環境でREADME手順により起動し、Frontend→health APIを確認できる
- 検証: Backend test、Frontend test／lint、secretがないこと
- リスク: 講義repoの不要機能を持ち込む。取り込み一覧をPRに記載する

### M2 音源・ライセンスデータモデルとfixtureを作る

- 領域／規模: DB／M
- 依存: P0-3、M1
- 成果物: Model、migration、固定fixture、ER図更新
- 作業: Source、AudioItem、LicenseEvidenceと制約を実装
- 完了条件: 重複・必須・無効化・根拠欠落を表現でき、fixtureを再投入できる
- 検証: Model test、migration check、fixture全件整合
- リスク: 規約本文を丸ごと保存し転載する。URL、状態、要約、確認日に限定する

### M3 説明可能な検索Serviceを実装する

- 領域／規模: Backend／M
- 依存: M2
- 成果物: filter、score、reason_code、0件理由を返すService
- 作業: 種別、カテゴリー、タグ、除外、前回feedbackを決定的に処理
- 完了条件: 固定クエリで順位と理由が再現し、存在しないIDを返さない
- 検証: 境界値、同点、0件、除外、無効音源の単体テスト
- リスク: 重みを思いつきで調整する。評価fixtureと変更理由を残す

### M4 探索Sessionと推薦UseCaseを実装する

- 領域／規模: Backend／M
- 依存: M3
- 成果物: SearchSession、Turn、Preference、RecommendationのModel／UseCase
- 作業: 初回、継続、条件差分、成功時保存、失敗時境界を実装
- 完了条件: 同じUUIDで条件を保持し、別／無効UUIDと部分失敗を処理できる
- 検証: Repository／LLMを置換したUseCase test、transaction test
- リスク: View肥大化、外部通信中の長いtransaction

### M5 確認質問とLLM Adapterを実装する

- 領域／規模: AI／M
- 依存: M3、M4、D-007決定
- 成果物: schema、Question Service、local LLM Adapter、timeout／fallback
- 作業: 不足項目判定は決定的にし、質問文の自然化と条件抽出だけをLLMへ任せる
- 完了条件: 広い入力で質問が1つ、明確な入力で不要質問をせず、未知項目を拒否
- 検証: 疑似LLMによる正常・不正JSON・timeout・上限テスト、実LLM手動確認
- リスク: ローカルモデル品質。ルールベースfallbackを残す

### M6 音源候補・試聴・根拠表示UIを実装する

- 領域／規模: Frontend／M
- 依存: P0-4、M2〜M5
- 成果物: 探索入力、条件表示、候補カード、audio control、根拠表示
- 作業: 待機、0件、要確認、失敗、外部リンクを含む状態を実装
- 完了条件: AC-01〜04、06〜09のUI部分を満たす
- 検証: component test、keyboard、focus、contrast、手動音声確認
- リスク: 複数音源の同時再生、ブラウザ自動再生制限、CORS

### M7 A/B比較とフィードバック再推薦を実装する

- 領域／規模: 横断／M
- 依存: M4、M6
- 成果物: pair選択、比較UI、winner／reason保存、再推薦反映
- 作業: 似すぎない2件、同一ID拒否、選択なし、自由理由を扱う
- 完了条件: AC-05を満たし、比較結果が次のreason_codeまたは条件差分に反映
- 検証: pair logic単体、API、UI、E2E
- リスク: 「異なる」の定義が曖昧。差分軸を明示する

### M8 代表シナリオのE2Eとアクセシビリティ確認を追加する

- 領域／規模: 品質／M
- 依存: M6、M7
- 成果物: 安定した疑似LLM E2E、accessibility checklist、失敗ケース
- 作業: 初回→質問→候補→再推薦→A/B→決定を自動化
- 完了条件: AC-01〜09とテストの対応表があり、CI候補コマンドが成功
- 検証: Backend、Frontend、E2E、secret scan
- リスク: 実LLM文面に依存する不安定テスト。schemaと固定応答を使う

### M9 評価機能と比較実験を行う

- 領域／規模: 評価／M
- 依存: M8
- 成果物: 評価タスク、記録形式、baseline、結果表、限界
- 作業: カテゴリーのみ、自然言語、対話＋A/Bを同じ条件で比較
- 完了条件: AC-10を実施し、所要時間、試聴回数、満足度を説明可能
- 検証: 欠損、時計、順序効果、データversionを確認
- リスク: 少数評価の一般化。探索的結果として限界を書く

### M10 README・設計・デモ手順・発表根拠を仕上げる

- 領域／規模: 文書／M
- 依存: M9
- 成果物: セットアップ、操作、構成、規約、評価結果、既知制約、デモ台本
- 完了条件: 新しい環境で再現でき、講義との対応と技術選定理由を説明できる
- 検証: リンク、手順、実装との一致、秘密情報、ライセンス表示をレビュー
- リスク: 実装後に文書だけ古くなる。同じPRで更新する

## 4. 発展Issue候補（MVP完了後のみ）

| ID | 候補 | 着手条件 |
| --- | --- | --- |
| X1 | テキストEmbedding＋ChromaDB | M3 baselineで意味の言い換え失敗が再現し、改善を測れる |
| X2 | Openverse横断検索 | 個別license確認フロー、rate limit、無効化を設計できる |
| X3 | Freesound API | 非商用範囲、API key、credit、音源別licenseを受け入れる |
| X4 | 音響特徴量 | 対象音源の分析許諾と、改善したい検索課題が明確 |
| X5 | 参考音源類似検索 | 音源アップロードの権利・privacy・保存方針を決める |
| X6 | 外部公開・複数利用者 | 認証、Session所有権、rate limit、privacyを別設計する |

## 5. 依存関係

```mermaid
flowchart TD
    P01[P0-1 要件合意] --> P02[P0-2 土台決定]
    P01 --> P03[P0-3 音源確定]
    P01 --> P04[P0-4 UIワイヤー]
    P02 --> M1[M1 環境]
    P03 --> M2[M2 データ]
    M1 --> M2
    M2 --> M3[M3 検索]
    M3 --> M4[M4 Session/UseCase]
    M3 --> M5[M5 質問/LLM]
    M4 --> M5
    P04 --> M6[M6 UI]
    M2 --> M6
    M5 --> M6
    M4 --> M7[M7 A/B]
    M6 --> M7
    M7 --> M8[M8 E2E/A11y]
    M8 --> M9[M9 評価]
    M9 --> M10[M10 文書/発表]
```

## 6. 受入条件との対応

| 受入条件 | 主なIssue | 主な検証 |
| --- | --- | --- |
| AC-01 | M2、M3、M4、M6 | Service、API、UI、E2E |
| AC-02 | M4、M5、M6 | UseCase、疑似LLM、E2E |
| AC-03 | P0-3、M2、M6 | データ照合、UI、keyboard |
| AC-04 | M3〜M6 | 条件差分、履歴、E2E |
| AC-05 | M7 | pair、API、UI、E2E |
| AC-06 | M2、M5、M6 | license欠落fixture、禁止生成確認 |
| AC-07 | M4〜M6 | timeout、失敗時未保存、UI状態 |
| AC-08 | P0-4、M6〜M8 | keyboard、focus、手動確認 |
| AC-09 | M1、M5、M8 | secret scan、外部なしE2E |
| AC-10 | M9、M10 | 比較実験、結果表、再現手順 |

## 7. 次の作業順序

1. P0-1の受入条件と並行して、P0-2〜P0-4の調査と設計案を進める。
2. P0の成果をレビューし、実装開始の確認後にM1以降のIssue本文を確定する。
3. M1〜M10を一括で「確定済み仕様」として起票せず、直近2〜3件だけをreadyにする。
4. 各Issueからbranchを作成し、Draft PRで早めに設計・差分を共有する。
5. 実装、テスト、文書を同じ変更理由でそろえ、レビュー後にmainへマージする。

## 8. 現在未実施

- 実装Issueの起票、ラベル、Milestone、Project更新
- プログラム・テスト・DB・migrationの変更
- 音源取得、外部APIキー発行、API実行
- build、test、lint、デプロイ
