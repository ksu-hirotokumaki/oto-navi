# OtoNavi 設計草案

状態: **MVP方針合意済み・構成詳細はレビュー中**
作成日: 2026-11-28

## 1. 設計目標

- 対話とA/B比較で探索条件を更新できる
- 候補・作者・利用条件をAIの推測から分離する
- 追加費用なしのローカルデモを成立させる
- 講義のReact、Backend、RDB、ReAct、UseCase、テストを説明できる
- Embedding、外部API、音響特徴量を後から比較追加できる
- 個人開発として理解・検証できる大きさに保つ

## 2. 構成選択肢

| 選択肢 | 概要 | 利点 | 欠点 | 判断案 |
| --- | --- | --- | --- | --- |
| A. 講義システム全体を土台 | React＋Django＋PostgreSQL＋Ollama＋ChromaDB＋Dockerを派生 | 授業資産と既存テストを最大活用 | 不要機能・構成が多く、理解と保守が重い | 見送り |
| B. 講義構成の部分利用 | React、Django API、RDB、Ollamaを候補とし、必要部分を選ぶ | 学習内容とMVPのバランスが良い | 取り込む範囲とApache-2.0表示の整理が必要 | **方針合意。構成とファイル範囲は準備Issueで検討** |
| C. Django単体の小規模アプリ | Django template中心、必要ならJavaScript | 最短で動かしやすい | React演習を活かしにくく、UI比較が窮屈 | 期限が厳しい場合の代替 |
| D. Frontendのみ | 固定JSONとブラウザ内処理 | 最も小さい | 履歴、外部秘密、UseCase、DBの学習を活かせない | 不採用案 |

## 3. 論理構成の候補

```mermaid
flowchart LR
    UI[React UI] --> API[Django REST API]
    API --> UC[Recommendation UseCase]
    UC --> QS[Question Service]
    UC --> SS[Search Service]
    UC --> LS[License Service]
    UC --> RS[Recommendation Service]
    UC --> DB[(RDB)]
    QS --> LLM[LLM Adapter]
    RS --> LLM
    LLM --> LOCAL[Local Ollama]
    SS -. optional .-> VECTOR[Embedding / ChromaDB]
    SS -. Phase 2 .-> EXT[External Source Adapter]
```

外部API、ChromaDB、音響特徴量は破線の任意要素とし、MVPの最初から依存しない。

## 4. 責務

| 層・部品 | 担当 | 担当しない |
| --- | --- | --- |
| View／Controller | 認証方針に従うHTTP受付、Serializer呼出し、UseCase呼出し、HTTP応答 | 検索スコア、LLM反復、直接DB更新 |
| Serializer | 文字列長、enum、UUID、件数、型、空入力の検証 | 推薦判断、会話保存 |
| Recommendation UseCase | セッション取得／作成、条件更新、質問か検索かの判断、Service呼出し、成功時保存 | HTTP status、SDK固有処理 |
| Question Service | 不足条件の判定、確認質問候補、同じ質問の反復防止 | 音源取得、ライセンス断定 |
| Search Service | フィルター、スコア、候補集合、0件理由 | 会話文生成、外部規約の解釈 |
| Recommendation Service | 多様性を考慮した上位候補、A/Bの差分軸、候補ID検証 | 存在しない候補の生成 |
| License Service | 保存済み根拠から表示状態、クレジット、要確認理由を組み立てる | 法的助言、根拠のない補完 |
| LLM Adapter／Runner | 構造化条件抽出、確認質問の自然化、許可ツール反復、上限・timeout | ORM、任意コード実行 |
| Repository／Model | 音源、根拠、セッション、turn、推薦、比較、評価の永続化 | 推薦規則 |
| External Source Adapter | API認証、rate limit、応答変換、障害隔離 | UI、DB transaction全体 |

講義第7回の考え方を適用するが、クラス数を増やすこと自体は目的にしない。MVPではQuestion／Search／Licenseの3つを分け、変更理由とテスト境界が同じ処理はまとめる。

## 5. 主な処理フロー

### 初回探索

```mermaid
sequenceDiagram
    actor User
    participant UI
    participant API
    participant UC as UseCase
    participant Q as Question Service
    participant S as Search Service
    participant DB

    User->>UI: 種別・カテゴリー・自由文
    UI->>API: 探索開始
    API->>UC: 検証済み入力
    UC->>Q: 不足・矛盾を確認
    alt 確認が必要
        Q-->>UC: 質問と不足項目
        UC->>DB: セッション・条件・質問を保存
        UC-->>UI: clarification_required
    else 検索可能
        UC->>S: 検索条件
        S-->>UC: 候補IDとスコア根拠
        UC->>DB: 条件・推薦イベントを保存
        UC-->>UI: 候補と検証済み表示情報
    end
```

### 試聴後の再推薦

1. 利用者の感想を入力検証する。
2. 既存の明示条件とフィードバックを読み込む。
3. 変更する条件と維持する条件を分ける。
4. 検索結果から候補IDを得る。
5. 前回と同一候補だけにならないように多様性を調整する。
6. 成功したturn、条件差分、候補を短いtransactionで保存する。

LLM外部通信の間はDB transactionを保持しない。失敗時に利用者入力だけ、または空の推薦イベントだけを残すかはAPI契約時に決める。推奨は「失敗ログは別に記録し、会話turnは成功時にまとめて保存」。

## 6. データモデル案

```mermaid
erDiagram
    AUDIO_SOURCE ||--o{ AUDIO_ITEM : provides
    AUDIO_SOURCE ||--o{ LICENSE_EVIDENCE : has
    AUDIO_ITEM ||--o{ AUDIO_ITEM_LICENSE : governed_by
    LICENSE_EVIDENCE ||--o{ AUDIO_ITEM_LICENSE : supports
    SEARCH_SESSION ||--o{ CONVERSATION_TURN : contains
    SEARCH_SESSION ||--o{ PREFERENCE_STATE : snapshots
    SEARCH_SESSION ||--o{ RECOMMENDATION_EVENT : produces
    RECOMMENDATION_EVENT ||--o{ RECOMMENDATION_ITEM : includes
    AUDIO_ITEM ||--o{ RECOMMENDATION_ITEM : recommended
    SEARCH_SESSION ||--o{ COMPARISON_FEEDBACK : records
    AUDIO_ITEM ||--o{ COMPARISON_FEEDBACK : compared
```

### MVPで必要な表候補

| Entity | 主な項目 | 備考 |
| --- | --- | --- |
| AudioSource | name、homepage、terms_url、checked_at、policy_status | 配布元単位の根拠 |
| AudioItem | title、creator、kind、source_page、preview/local path、duration、tags、active | 音源の正本メタデータ |
| LicenseEvidence | source、license_code、official_url、checked_at、attribution、notes | 規約根拠。本文転載は避ける |
| SearchSession | uuid、status、started_at、search_mode | MVPは単一利用者、所有者なし候補 |
| ConversationTurn | session、role、content、created_at | 内部推論・APIキーは保存しない |
| PreferenceState | session、version、kind、categories、tags、free_text | JSONを使う場合も許可キーを決める |
| RecommendationEvent | session、mode、query_snapshot、algorithm_version、created_at | 再現性用 |
| RecommendationItem | event、audio_item、rank、score、reason_code | 自然文理由だけでなくcodeを残す |
| ComparisonFeedback | session、left_item、right_item、winner、reason、created_at | A/Bの学習用 |

`AudioItem`とタグの多対多を正規化するか、少数データとしてJSON配列にするかは未決。検索と管理の簡単さを実測して決める。

### M2の実装範囲（2026-11-29）

```mermaid
erDiagram
    SOURCE ||--o{ AUDIO_ITEM : distributes
    AUDIO_ITEM ||--o| LICENSE_EVIDENCE : documents
    SOURCE {
        string code PK
        string name
    }
    AUDIO_ITEM {
        string code PK
        string source_id FK
        string title
        string creator
        string kind
        string source_url
        boolean is_active
    }
    LICENSE_EVIDENCE {
        string item_id PK, FK
        string name
        string license_url
        string terms_url
        date checked_at
    }
```

- **講義で扱った内容**。第6回PDFのp.8〜20とORM演習を踏まえ、関連するデータを3表に分け、外部キーと制約をDjango ORMで定義してマイグレーションでSQLiteへ反映した。 [講義資料・演習対応表](course-materials-map.md)
- **OtoNaviでの判断**。上のER図は実装済み部分を示す。候補ごとに現在表示する根拠は1件までとした。同じ配布元に別条件の素材が加わっても、素材ごとに確認日と根拠を保持できる。中間表で複数条件や履歴を管理する草案は、素材に複数条件が付く段階で再検討する。現在の構成では、共通の規約を更新する場合も、変更が及ぶ素材の根拠をそれぞれ確認する。
- **データと表示の境界**。固定データには候補ID、公式名称、制作者、出典URL、規約URL、ライセンスURL、確認日を記録する。読み取り専用の `GET /api/audio-items/` は公開対象だけを候補ID順に返す。APIは保存された根拠の有無とURLの形式を確認し、必要な項目がそろった場合にクレジット例を組み立てる。公式ページの内容は調査時点の記録で、再確認に使えるように日付とリンクを表示する。 [候補と公式出典](research/demo-audio-candidates.md)
- **外部公式資料**。一対一の関連、初期データの読み込み、スキーマ変更の管理についてDjango 5.2公式資料を2026-11-29に確認した。 [一対一の関連](https://docs.djangoproject.com/en/5.2/topics/db/examples/one_to_one/) · [fixture](https://docs.djangoproject.com/en/5.2/topics/db/fixtures/) · [マイグレーション](https://docs.djangoproject.com/en/5.2/topics/migrations/)

## 7. 検索・推薦の段階

### Level 0: 固定フィルター＋説明可能スコア（MVPの基準）

- 種別と必須カテゴリーで絞る
- タグ一致、除外条件、長さ等に重みを付ける
- 前回の却下理由を減点する
- 上位から似すぎない候補を選ぶ
- `matched_tags`、`unmatched_preferences`等を理由codeとして返す

利点: 無料、速い、再現可能、単体テストしやすい。
欠点: 言い換えと未知表現に弱い。

### M3で実装した検索の基準（2026-11-29）

| 音の種類 | カテゴリー表示 | APIの値 | 候補ID |
| --- | --- | --- | --- |
| BGM | 木琴 | `wood_mallet` | B01、B02 |
| BGM | ポップス・ピアノ | `pop_piano` | B03、B04 |
| 効果音 | アイテム取得 | `game_item` | S01、S02 |
| 効果音 | ボタン操作 | `button` | S03、S04 |

カテゴリーはOtoLogicの公式ページと素材名を基にした試行用の分類。 `AudioItem.category` を追加し、既存の候補IDに値を入れるデータマイグレーションを使う。候補が8件の間は1素材につき1カテゴリーとし、テーブルを増やさず検索条件を検証する。複数カテゴリーを持つ素材が必要になった時点で、カテゴリー表との多対多にする案を比較する。現在の並びは候補ID昇順で、一致の強さを表すスコアは付けていない。 [候補と公式出典](research/demo-audio-candidates.md)

読み取り専用の `GET /api/audio-search/` は任意の `kind`（`bgm` または `sfx`）と `category` を受け取る。両方あればAND条件。条件なしでは公開中の全件を返す。未定義の値と、種別に合わないカテゴリーはHTTP 400を返す。

| 応答項目 | 内容 |
| --- | --- |
| `items` | 一致した候補。M2の音源・規約情報にカテゴリー名とコードを加える |
| `match_reason` | カテゴリー指定時は `category_match`、種類のみの指定時は `kind_match`。表示文を添える。条件なし・0件では `null` |
| `empty_reason` | 結果がある場合は `null`。条件つきで0件なら `no_matches`、条件なしで公開候補が0件なら `catalog_empty` |
| `categories` | 選択肢のコード、日本語名、対応する音の種類 |

- **講義の適用**。第5回の実装・テスト・仕様文書を対応させる進め方と、第7回の責務分離を適用した。ViewはHTTPを受け、Serializerが入力を検証し、Search ServiceがSQLiteの絞り込みと理由を返す。セッションを扱うUseCaseからも同じ検索を呼べる構造にした。 [講義資料・演習対応表](course-materials-map.md)
- **外部公式資料**。Djangoのデータマイグレーション、DRFの選択肢検証、W3Cの検索結果件数と0件の通知方法を2026-11-29に確認した。検索結果の件数はフォーカスを移動せずに伝えられるよう、同じステータス要素へ表示する。 [Django](https://docs.djangoproject.com/en/5.2/topics/migrations/#data-migrations) · [DRF](https://www.django-rest-framework.org/api-guide/fields/#choicefield) · [W3C](https://www.w3.org/WAI/WCAG22/Techniques/aria/ARIA22)

### Level 1: テキストEmbedding（条件付き）

- 自由文と音源説明を同じモデルでEmbeddingする
- メタデータfilter後にVector類似度を加える
- Level 0と同じ音源集合・固定クエリで、言い換えの検索精度と応答時間を比較して採否を決める

少数データでは単純スコアとの差が出ない可能性がある。ChromaDBはLevel 1採用時に検討する。

### Level 2: 音響特徴量（発展）

- tempo、duration、energy等の解釈可能な特徴から開始する
- 規約上分析可能な音源だけを対象にする
- 抽出器とversionを記録する

### Level 3: 外部横断検索（発展）

- OpenverseまたはFreesound Adapterを候補にする
- sourceごとのlicense、rate limit、failureを分離する
- 外部結果をそのままDBの検証済みデータに昇格させない

## 8. LLM／ReAct設計案

対話の主経路はローカルOllamaとする。停止・タイムアウト・無効な応答が起きた場合は、既存の条件と候補を維持し、代替モードであることを伝えてルールベースの質問・検索を使う。モデル名、上限、ReActを採用する範囲は詳細設計で決める。

### M5で実装した確認質問の基準（2026-11-29）

- 初回検索ではルールで確認の要否を決める。Ollamaを候補条件の提案に使う場合は、利用者が選んでから反映する。 [採用判断と測定](research/clarification-benchmark.md)
- 探索条件を更新する前に、ルールが質問または検索のどちらかを決める。質問は不足または矛盾している項目について一つだけ返す。回答を選ぶと、その条件で既存の検索を一度実行する。質問中は直前に確定した条件と候補を保持する。
- `POST /api/search-clarification/` は `kind`、`category`、`preference`（任意、200文字以内）をJSONで受け取る。同一オリジンのCSRF対策を適用する。応答は `ask`（質問コード、文面、回答候補、必要時の通知）または `search`（適用する種類・カテゴリー、必要時の通知）。自由文と質問は処理中の画面だけに持ち、選択後に種類・カテゴリーをM4のAPIで保存する。自由文はカテゴリー名に一致した場合に使用し、明るさなど未対応の希望は結果に反映されていないことを表示する。
- **講義の適用**。第7回を踏まえ、HTTPの受付、入力検証、質問判定、検索と保存の境界を分けた。第2回の構造化出力の検証は、後続のモデル比較で使用する。 [講義資料・演習対応表](course-materials-map.md)
- **外部資料と設計判断**。W3Cの通知方法を参照して検索件数と状態を伝え、質問にフォーカスを送ってキーボードでも回答できるようにした。Ollama公式資料の出力検証例を比較案に記録した。確認日は2026-11-29。 [W3C](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html) · [Ollama公式](https://docs.ollama.com/capabilities/structured-outputs) · [D-012](decision-log.md#d-012-最初の確認質問で採用する方式)

### 許可する役割

- 自由文を許可済み検索項目へ構造化する
- 足りない項目から、一つの確認質問を生成する
- 候補間の検証済み差分を自然な言葉で説明する
- 利用者のフィードバックを「維持／強める／弱める／除外」へ変換する

### 許可しない役割

- DBにない音源、作者、URL、ライセンスの生成
- 規約の最終判断
- 任意URL取得、任意コード、任意ファイル操作
- 音源ダウンロードや外部投稿

### Tool候補

| Tool | 入力 | 出力 | 上限 |
| --- | --- | --- | --- |
| `search_audio` | kind、categories、tags、exclude、limit | 候補ID、score、reason_code | limitは1〜5 |
| `get_audio_details` | 許可済みaudio IDs | 検証済み表示項目 | 1回5件以内 |
| `get_license_evidence` | audio ID | source、status、official URL、checked_at | 読み取り専用 |
| `compare_audio` | 2 IDs、axes | 検証済み属性差 | 同一ID不可 |
| `update_preferences` | 許可済み差分 | 更新後状態 | enum／文字長制限 |

Runnerは最大step、timeout、出力長、tool schemaを制限する。モデルが出したIDは毎回DBで存在・有効性を検証する。ReActを使わず、UseCaseが決定的にTool順序を組む案も比較する。

### 最終課題の探索Agent（2026-11-30）

1. 「AIに条件を相談」で `POST /api/search-clarification/` に `use_model: true` を渡す。通常の「検索」は既存のルールを使う。
2. 探索Agentはルール版の選択肢を作る。入力から音・楽器・用途の文脈が確かめられる場合、Ollamaの `qwen3:4b` にローカルHTTPで1回問い合わせる。モデルの `search_audio` または `clarify` とカテゴリーを検証し、入力の文脈と矛盾する種類の提案を除く。
3. 画面は、検証を通った提案と既存の選択肢を表示する。選択済み条件との矛盾は画面に出す。相談中はカタログ検索とセッション更新を行わない。
4. 利用者が提案または手動の条件を選ぶと、既存の探索APIが条件の版を確認し、カタログを検索する。候補と利用条件はSQLiteの記録を表示する。モデルが停止した場合、応答期限を超えた場合、応答が不正な場合は手動の選択肢から続けられる。

第2回の構造化出力、第7回の通信・探索UseCase・保存の分離、第8回の状態表示と型付きPropsを適用した。通信はループバックに限定し、1回8秒のソケットタイムアウトと応答容量の上限を設けた。AC-11は画面から実モデルで、AC-07は実際の停止を画面で、タイムアウトと不正な応答をAPIの自動テストで確認した。 [設計判断 D-015](decision-log.md#d-015-最終課題と発表でのllmの扱い) · [講義資料・演習対応表](course-materials-map.md) · [検証記録](local-demo-plan.md#実モデルを接続した結果2026-11-30)

**外部公式資料（2026-11-30確認）**。OllamaのチャットAPIとJSON Schema指定を用い、Python標準ライブラリで接続先・タイムアウトを指定する。 [Ollama Chat API](https://docs.ollama.com/api/chat) · [Ollamaの構造化出力](https://docs.ollama.com/capabilities/structured-outputs) · [Python http.client](https://docs.python.org/3.13/library/http.client.html)

## 9. UI案

### 画面構成候補

1. 探索開始：BGM／効果音、カテゴリー、任意文
2. 探索ワークスペース：会話、現在条件、候補カード、試聴
3. A/B比較：2候補、再生／停止、選択、理由
4. 決定内容：選択候補、配布元、クレジット、公式規約、確認事項

小規模化のため、2〜4を同一画面の状態切替で実現する案を推奨する。

### アクセシビリティ

- ページを開いても音を自動再生しない
- 同時に複数音源を再生しない
- 再生状態をアイコンだけでなく文字と`aria`状態で表す
- 再生、停止、A/B選択、送信をキーボードで操作できる
- 候補更新後に見出しへフォーカスを移す、またはlive regionで通知する
- 波形や色だけを推薦理由にしない
- 外部リンクとダウンロードを区別する

W3C WCAG 2.2のうち、Audio Control、Keyboard、No Keyboard Trap、Contrast、Focus Visible、Target Size等をMVPチェック項目にする案とする。

### 第8回のReact・TypeScriptの適用（2026-11-30）

| 観点 | 実装・検証 |
| --- | --- |
| コンポーネントとProps（p.15〜18） | `AudioCard` は候補、規約、試聴状態を表示し、再生イベントを親へ返す。`ListeningConversation` は入力と履歴を表示する。表示用PropsとイベントをTypeScriptで確認する。 |
| StateとHooks（p.22〜29） | 検索・会話入力とAPI結果は `AudioCatalog` が管理する。`useAudioPreview` は再生中の要素を `useRef` に持ち、画面向けの状態だけを `useState` で返す。終了・画面離脱時は停止してイベントを解放する。 |
| 条件付き表示・リスト（p.19〜20） | 候補はカタログのID、履歴は会話IDを `key` にする。検索の待機、0件、失敗、成功と、試聴の読み込み・再生・エラーを文字で示す。 |
| レスポンシブ・アクセシビリティ（p.4） | 既存のGridとFlexによる折り返し、HTMLフォームとボタン、フォーカス輪郭、`role="status"` を生かす。幅320 CSS pxとデスクトップ幅で、横スクロールと代表操作を確認する。 |
| 再レンダリング（p.24〜25） | 今回は現行の少数カタログと履歴を対象とする。React DevTools Profiler等で入力や候補切替の遅延を確認し、問題が出た場合に `memo` 等の変更前後を測る。 |

TypeScriptは候補カード、試聴後の会話、音声再生Hookから段階導入した。`npm run typecheck` で変更したファイルを厳格に検査する。段階導入は差分と試聴・履歴の検証範囲を小さくできる一方、既存の親コンポーネントとAPI取得層はJavaScriptのため、呼び出し元までの型検査は次の移行対象になる。全面移行はフォームと通信まで一貫した型を持てるが、Agent接続と同時に変更すると原因の切り分けが難しくなる。APIから届くJSONの実行時検証は別に必要となる。

- **講義**。UIの責務と状態は第8回p.4、TypeScript・Props・描画・Hooksはp.15〜29を参照した。講義リポジトリの `frontend/src` の画面・サービス分離も確認した。 [講義のフロントエンド構成](https://github.com/MHonda119/special-software-plactice-2026/tree/main/frontend) · [資料対応表](course-materials-map.md)
- **外部公式資料（2026-11-30確認）**。Reactのコンポーネント分割・最小限のState・カスタムHooks、TypeScriptの厳格な型検証、WCAGの320 CSS pxでのリフローを参照した。 [Thinking in React](https://react.dev/learn/thinking-in-react) · [ReactとTypeScript](https://react.dev/learn/typescript) · [ReactのカスタムHooks](https://react.dev/learn/reusing-logic-with-custom-hooks) · [Reactのmemo](https://react.dev/reference/react/memo) · [TypeScriptのstrict設定](https://www.typescriptlang.org/tsconfig/strict.html) · [WCAG 2.2 リフロー](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html)

## 10. API契約候補

次の表は全体の案。実装済みの範囲は表の後に記載する。

| 操作 | 候補 | 用途 |
| --- | --- | --- |
| 探索開始 | `POST /api/search-sessions/` | 初期条件、質問または候補を返す |
| 対話継続 | `POST /api/search-sessions/{uuid}/turns/` | 感想・回答を送り、次の状態を返す |
| セッション取得 | `GET /api/search-sessions/{uuid}/` | 条件、会話、最新候補を復元する |
| A/B記録 | `POST /api/search-sessions/{uuid}/comparisons/` | winnerと理由を保存する |
| 音源詳細 | `GET /api/audio-items/{id}/` | 表示可能なメタデータと根拠 |

会話を既存講義Agent `execute`へ統合する案もある。OtoNavi固有の状態が多いため、`search-session`を明示する方が契約を説明しやすいが、既存資産の再利用性と比較して決める。

### M6のローカル試聴（2026-11-29）

- 外部サイトで再生する案はファイルを配備する手間が少ないが、通信や配布元の稼働状況に依存する。ローカル試聴では、照合済みのBGM2件をデモ機に配置し、Djangoのバイナリー配信を使う。音声のファイルと配布元の利用条件を、検索結果上で同じ候補IDに対応付けた。 [音源照合](research/demo-audio-candidates.md#正式配布ファイルの照合)
- 検索結果の `preview_url` は確認済みの候補・利用根拠・配置ファイルがそろった場合に返す。 `GET /api/audio-items/{code}/preview/` も同じ条件を確認する。条件が欠ける場合は候補カードに未配置の状態を表示し、読み込みに失敗した場合は再生操作の近くに案内を表示する。
- 自作の効果音はS05・S06の専用データで追加する。制作記録がある場合は `demo_only` とし、授業デモの試聴だけを案内する。Djangoは配置済みのWAVを既存の試聴APIで配信する。 [仮採用した効果音](research/demo-audio-candidates.md#自作の仮デモ音源)
- **講義の適用**。第7回に沿って、音源の配信可否と再生・停止の画面操作を分けた。ワイヤーフレームのキーボード操作と同時再生なしを実装した。 [講義資料・演習対応表](course-materials-map.md) · [ワイヤーフレーム](mvp-wireframe.md)
- **外部資料**。2026-11-29にDjangoの `FileResponse`、再生開始結果を受け取るHTMLメディアAPI、キーボード操作の基準を確認した。 [Django](https://docs.djangoproject.com/en/5.2/ref/request-response/#fileresponse-objects) · [MDN](https://developer.mozilla.org/en-US/docs/Web/API/HTMLMediaElement/play) · [W3C](https://www.w3.org/WAI/WCAG22/Understanding/keyboard.html)

### M4で実装した探索状態（2026-11-29）

SQLiteの `SearchSession` は探索ID（UUID）、最後に確定した種類、カテゴリー、更新番号を持つ。ブラウザは `sessionStorage` にIDだけを持つ。同じタブの再読み込み時にIDで条件を復元し、その条件で現在の候補を検索する。ブラウザだけに条件を持つ案は実装量が少ない。今回は後続の対話からも同じ状態を使えるように、条件をサーバー側で管理する案を選んだ。保存は最新条件に絞り、過去の候補一覧や会話履歴は後続で扱う。

| 操作 | 実装済みのAPI | 入力と結果 |
| --- | --- | --- |
| 探索開始 | `POST /api/search-sessions/` | クライアントが作るUUIDを `id` に指定する。任意の `kind` と `category` を保存して201を返す。同じIDと初期条件での再送は現在の版が1の場合に200を返す |
| 条件復元 | `GET /api/search-sessions/{uuid}/` | 保存した条件と現在の検索結果を返す。未知のIDは404で、画面は音源一覧に戻る |
| 条件更新 | `PATCH /api/search-sessions/{uuid}/` | 現在の `revision` と変更する条件を指定する。省略は維持、空文字は解除。矛盾する組み合わせは400、版が古い更新は409 |

レスポンスはM3の検索結果に `session`（`id`、`kind`、`category`、`revision`）を加える。例えばBGM・木琴の版1に `{"revision":1,"category":"pop_piano"}` を送ると、BGMを維持したままポップス・ピアノに変わる。

- **講義の適用**。第7回の責務分離に沿って、ViewがHTTP、Serializerが入力形式、UseCaseが保存済み条件との合成・検索・保存、Search Serviceが候補の抽出と理由を担当する。検索成功後に、読んだ版と一致する行だけを1回の更新で書き換える。競合したときは新しい条件を読み直せる。 [講義資料・演習対応表](course-materials-map.md)
- **外部公式資料**。Djangoの条件付き更新、CSRF対策、タブ単位のブラウザ保存を2026-11-29に確認した。探索APIはローカル利用を前提とする。Djangoがブラウザからの書き込みを同一オリジンとして検証できるよう、Viteの転送でブラウザが接続したホスト名とポートを維持する。 [Djangoの更新](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#update) · [DjangoのCSRF対策](https://docs.djangoproject.com/en/5.2/howto/csrf/) · [MDNのsessionStorage](https://developer.mozilla.org/en-US/docs/Web/API/Window/sessionStorage)

### M7のA/B比較と記録（2026-11-29）

- 検索結果にある試聴可能な同じ種類の2件を選ぶ。再生処理は通常の候補カードと共有し、AとBの切り替えで片方を止める。選択はキーボードで操作できるラジオボタン、理由は必須で200文字以内。再読み込み時はその探索の最後の記録を表示する。
- `POST /api/search-sessions/{uuid}/comparisons/` は比較ID、探索の版番号、候補ID2件、A/Bの選択、理由を受け取る。最初の保存は201。同じID・内容での再送は保存済みの記録を200で返す。条件に合わない音源は400、古い版からの新しい保存は409。探索を再取得すると `latest_comparison` から直近の記録を確認できる。
- ブラウザだけに下書きを置く案は実装量が少ない。選んだ結果を再推薦にも使えるように、`ComparisonFeedback` を探索に関連付けてSQLiteへ保存した。検索条件と別に保存するため、理由を記録した状態を再読み込みで確かめられる。
- **講義の適用**。第7回に沿い、入力検証、現在の探索と候補の照合、保存を分けた。採用候補や利用条件の判定は既存の検索と試聴で使う処理を共用する。 [講義資料・演習対応表](course-materials-map.md)
- **外部公式資料**。Djangoのトランザクションと、A/Bの片方を選ぶHTMLのラジオボタンを2026-11-29に確認した。SQLiteでは探索の版の照合から記録までを一つのトランザクションにする。 [Django](https://docs.djangoproject.com/en/5.2/topics/db/transactions/#controlling-transactions-explicitly) · [MDN](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/input/radio)

### M7の比較理由による再推薦（2026-11-29）

同じ探索の直近の比較を使う。理由に「テンポ」「速さ」「ゆっくり」などがあればテンポ、「余韻」「残響」「響きが残る」などがあれば余韻を比較軸とする。短いルールで軸だけを判定し、具体的にどの値を好むかは利用者が選んだ音を基準にする。理由の言い換えに対応できる範囲は限られる。モデルに理由の解釈を任せる案には表現の幅があるため、必要になった時点で誤認識と費用・待ち時間を比較する。

| 絞り込んだ結果 | 確認値 | 並び替えの例 |
| --- | --- | --- |
| BGM・木琴 | B01 95 BPM、B02 84 BPM | B02を選んで「話の邪魔にならない速さ」と保存し再検索すると、B01・B02からB02・B01へ変わる |
| 効果音・ボタン操作 | S05の後半は無音、S06は同一区間の振幅が約−35.6 dBFS（0.12〜0.50秒のRMS） | S06を選んで「余韻があるから」と保存し再検索すると、S06・S05を先に表示する |

通常の検索で候補を絞った後、同じ種類の確認値がある音を選んだ音との差の絶対値で並べる。測定値のない候補は末尾で通常順を保つ。同じ値なら選んだ候補を先頭にし、残りは元の順序を保つ。比較した2件が現在の結果に揃わない場合、試聴できない場合、確認値がない場合、理由から軸を一つに決められない場合は通常順と理由を返す。利用条件、配布元、検索条件は現在のカタログと探索から参照する。 [確認値と出典](research/demo-audio-candidates.md)

- セッションAPIは `feedback_ranking` に適用状況、比較軸、説明を返す。画面の「選んだ理由で再検索」や同じ探索の再読み込みで、同じ条件に対する順位を確認できる。
- **講義の適用**。第5回に沿ってAC-05の例をテストで追えるようにした。第7回に沿い、検索条件に合う候補の抽出と比較記録を使う並び替えを分けた。 [講義資料・演習対応表](course-materials-map.md)
- **外部公式資料**。Pythonの同順位でも順序を保つソートと、OtoLogicの公式BPMを2026-11-29に確認した。 [Python公式](https://docs.python.org/3.13/howto/sorting.html#sort-stability-and-complex-sorts) · [OtoLogic公式配布ページ](https://otologic.jp/free/bgm/wood_mallet01.html)

### 木琴BGMの試聴後の会話（2026-11-29）

最初の検証は了承を得た木琴BGMの例を使用する。`POST /api/search-sessions/{uuid}/listening-feedback/` で感想のID、探索の版番号、感想（1〜200文字）を送る。JSONの入力項目を検証してから、UseCaseが現在の探索の版を照合し、感想と判定をSQLiteに保存する。同じIDと内容で再送した場合は既存の記録を返し、古い版からの新規記録や同じIDで異なる内容は409を返す。探索を取得すると最新20件の感想と定型の返答が時系列で返る。

種類・カテゴリーを維持し、確認済みBPMを持つ木琴BGM2件を試聴できる場合に、テンポの優先方向を反映する。「もう少しゆっくり」では84、95 BPMの順となる。定型の言い回し全体を照合し、否定や複数の要望が混じる感想は順位を保って履歴に残す。種類・カテゴリーを手動で変えると会話による調整の適用を終える。同じ探索では過去の履歴を参照できる。A/Bの記録とテンポ指定が重なった場合は、新しい適用可能なテンポ指定か、その後に保存したA/B記録を使う。利用条件の根拠は現在のカタログから取得する。

短いルールは一貫して再現でき、今回の例を追加費用なしで通せる。表現を限定するため、対応できる入力の幅は狭い。ローカルモデルに言い換えの解釈を任せる案は幅を広げられる可能性があり、否定を含む入力での誤認識、待ち時間、提案の検証が必要になる。モデルの追加判断と、短さ・硬さの異なる効果音を使う受入例は後続の検討事項とする。[最初の検証のIssue #24](https://github.com/ksu-hirotokumaki/oto-navi/issues/24)

- **講義の適用**。第5回p.18、27〜30の手順に沿い、FR-06・AC-04の最初の例をIssueとテストで追えるようにした。第7回p.3〜8に沿い、通信、入力検証、探索の版チェックと保存、順位計算に責務を分けた。[講義資料・演習対応表](course-materials-map.md)
- **外部公式資料（2026-11-29確認）**。Djangoの `atomic()` で版の照合と保存を一つのトランザクションにする。WCAG 2.2の達成基準4.1.3を参照し、候補件数と順位の理由を通知領域に出す。BPMはOtoLogicの個別の曲情報を使う。[Django公式](https://docs.djangoproject.com/en/5.2/topics/db/transactions/#controlling-transactions-explicitly) · [W3Cの達成基準4.1.3の解説](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html) · [OtoLogic公式配布ページ](https://otologic.jp/free/bgm/wood_mallet01.html)

## 11. セキュリティ・プライバシー

- MVPはlocalhostに限定し、CORSを広く開けない
- 外部APIキーはサーバー環境変数へ置き、Frontendへ渡さない
- 会話入力、URL、UUID、JSON、LLM tool argsを検証する
- エラーにsecret、内部prompt、stack traceを含めない
- 外部APIのtimeout、rate limit、最大件数を設定する
- ログは候補IDとstatusを中心にし、会話本文は必要性を確認する
- 公開する場合は、認証とSearchSessionの所有権を別Issueで必須にする

OWASP API Security Top 10とSecrets Managementは実装時のレビュー観点に使うが、MVPへ企業向けVaultを必須導入するような過剰対応はしない。

## 12. テスト戦略

| 層 | 主な確認 | 外部依存 |
| --- | --- | --- |
| Service単体 | スコア、除外、0件、A/B差分、license status | なし |
| UseCase単体 | 質問→検索→保存順、履歴、失敗時未保存 | LLM／Repositoryを置換 |
| API | 型、範囲、UUID、status、JSON契約 | LLMを置換、テストDB |
| DB | 制約、関連、transaction、migration | テストDB |
| UI component | 入力、待機、0件、エラー、キーボード、再生状態 | APIを置換 |
| E2E | 代表シナリオ、A/B、公式リンク表示 | 固定データ、安定したLLM疑似応答 |
| 手動 | 実ローカルLLM、音質、使いやすさ、主要ブラウザ | ローカル環境 |

LLMの文面一致ではなく、schema、候補IDの包含関係、禁止IDがないこと、質問種別、失敗時動作を検証する。

## 13. パフォーマンスとコスト

- 検索は少数データから開始し、DB indexは実クエリに必要なものだけ付ける
- LLM呼出しは1 turnあたり上限を設け、確認質問が不要な場合は呼ばない構成も比較する
- 会話履歴は全文を無制限に送らず、明示Preference Stateを正本にする
- 外部APIはcache条件が規約上許される場合だけcacheする
- 実測前に複雑な非同期基盤や分散cacheを導入しない

## 14. 未決事項

[要件定義草案](requirements-draft.md)の未決事項に加え、次を設計レビューで決める。

1. `search-session`専用APIか、講義Agent API拡張か
2. SQLiteで開始するか、講義と同じPostgreSQLを最初から使うか
3. タグの正規化とPreference StateのJSON schema
4. LLM失敗turnを会話へ保存するか、別の実行ログだけにするか
5. 音源ファイルのリポジトリ同梱、Git LFS、ローカル取得手順のどれを使うか
6. 固定データの件数とカテゴリー構成
