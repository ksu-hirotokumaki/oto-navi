# おとなび（OtoNavi）

対話型AIによるフリーBGM・効果音探索支援システムです。

> [!IMPORTANT]
> MVPの基本方針は2026-11-28に合意しました。現在はローカルで音源候補8件を種類・カテゴリーで検索し、一致した理由と利用条件を確認できます。

## 解決したい課題

動画やゲームの制作では、イメージに合う音素材を見つけるまでに、多くの検索と試聴が必要です。また、「もう少し軽い」「緊張感はあるが怖すぎない」といった感覚的な希望は、最初から検索語として表現しにくいことがあります。

OtoNaviは、カテゴリーと自由文を入口に、試聴後の感想、AIからの確認質問、特徴の異なる候補のA/B比較を通じて、利用者の希望を段階的に整理しながら候補を絞ることを目指します。

## 現在のMVP候補

- BGM／効果音とカテゴリーを選び、任意の希望を自然言語で入力する
- 候補を試聴し、配布元、制作者、利用条件、公式規約へのリンクを確認する
- 曖昧な希望には、推薦前に一度に一つの確認質問を返す
- 試聴後の感想を会話履歴へ反映して再推薦する
- 特徴の異なる2件をA/B比較し、選択理由を次の推薦へ反映する
- 根拠が確認できない利用条件は断定せず、「要確認」と表示する

音響特徴量、外部サイト横断検索、参考音源による類似検索は発展候補です。許諾、開発期間、必要性を確認するまではMVPへ含めません。

## 開発原則

- 講義資料・演習を一次資料として活用し、外部の公式資料による補足と区別する
- 要件、受入条件、対象外、未決事項を先に記録し、実装前に確認する
- mainへ直接変更せず、Issue、作業ブランチ、Pull Request、レビューを使う
- 追加費用0円とローカルデモを優先し、有料APIを必須にしない
- 音源、規約、APIキー、会話内容を必要以上に取得・保存・公開しない
- AIの出力を事実の正本にせず、音源メタデータと利用条件は検証済みデータから表示する
- 個人開発の期間と授業評価に見合わない過剰設計を避け、動く縦の一切りを優先する

詳細は[開発方針](docs/development-policy.md)を参照してください。

## 準備資料

| 文書 | 内容 | 状態 |
| --- | --- | --- |
| [講義資料・演習対応表](docs/course-materials-map.md) | PDFの資料名・ページ、演習パス、OtoNaviへの適用 | 確認済みの資料対応 |
| [要件定義草案](docs/requirements-draft.md) | 機能・非機能要件、受入条件、対象外、未決事項 | 方針合意・詳細レビュー中 |
| [MVPの受入確認と比較評価](docs/mvp-acceptance-and-evaluation.md) | 合格条件、3方式の比較手順、記録表 | Issue #2 レビュー案 |
| [ローカルデモ構成](docs/local-demo-plan.md) | 講義コードの再利用範囲、作業Macの確認、Ollama測定手順 | Issue #3 レビュー案 |
| [デモ用音源候補](docs/research/demo-audio-candidates.md) | OtoLogicのBGM・効果音8件と個別の出典・表示条件 | Issue #4 レビュー案 |
| [画面ワイヤーフレーム](docs/mvp-wireframe.md) | 検索、試聴、A/B比較、再推薦と異常時の操作 | Issue #5 レビュー案 |
| [設計草案](docs/architecture-draft.md) | 構成、責務、データ、検索段階、選択肢比較 | 方針合意・詳細レビュー中 |
| [音源・外部サービス調査](docs/research/audio-sources.md) | 公式規約、API、費用、試聴・分析・再配布の可否 | 2026-11-28確認 |
| [Issue分解案](docs/issue-plan-draft.md) | 準備Issueと、実装候補の依存・完了条件 | 準備Issueを追跡中 |
| [設計判断記録](docs/decision-log.md) | 決定・提案・未決を区別した記録 | 更新中 |

## 合意したMVPの進め方

1. 講義のサンプルから、最初のデモに必要な部分を選んで使う。
2. OtoLogicのCC BY 4.0素材からBGMと効果音を少数選び、個別の配布ページと利用条件を確認したうえで、クレジット付きのローカルデモに使う。
3. カテゴリーとメタデータによる検索を比較の基準にする。Embeddingは同じデータと評価課題で効果を比較して採否を判断する。
4. 対話はローカルOllamaを基本にし、利用できない場合は状態を明示してルールベースの質問や検索を提供する。

## 成功の見方（案）

カテゴリーのみ・自然言語・対話＋A/B比較の3方式を、同じ音源集合と探索課題で比べる案です。候補決定までの時間、試聴回数、最終候補の満足度、公式配布元とクレジット条件を確認できたかを記録します。[比較手順と記録表](docs/mvp-acceptance-and-evaluation.md)

## Macでローカル起動

Python 3.13とNode.js 22.12以降を用意します。以下はこのリポジトリのルートから実行します。初回の依存パッケージ取得にはインターネット接続が必要です。

1つ目のターミナルでDjangoを起動します。

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python backend/manage.py migrate
.venv/bin/python backend/manage.py loaddata demo_audio
.venv/bin/python backend/manage.py runserver 127.0.0.1:8000
```

2つ目のターミナルでReactを起動します。

```sh
cd frontend
npm ci
npm run dev
```

[ローカル画面](http://127.0.0.1:5173/)の「音源カタログ」にBGM4件と効果音4件が表示されます。各候補で公式配布ページ、制作者、ライセンス、公式規約、確認日、クレジット表記例を確認できます。公式情報の根拠が不足する候補は「利用条件は要確認」と理由を表示します。カードのデータは [`GET /api/audio-items/`](http://127.0.0.1:8000/api/audio-items/) で確認できます。

「音の種類」で「効果音」、「カテゴリー」で「ボタン操作」を選んで「検索」を押すと、S03とS04が候補ID順に表示されます。各カードに「カテゴリー『ボタン操作』に一致」と表示されます。「条件を解除」で全件に戻ります。 [APIの応答例](http://127.0.0.1:8000/api/audio-search/?kind=sfx&category=button)

M2の時点で音源を登録済みの場合は、`migrate` を実行すると既存の8件にカテゴリーが入ります。

`loaddata demo_audio` は同じ候補IDでデモ8件を読み込み直します。繰り返しても件数は増えません。同じIDのデモデータを編集していた場合は収録時の値に戻ります。

画面下の「ローカル動作確認」で「接続できました」と表示されれば、ReactからDjango APIを通してSQLiteに接続できています。 [`GET /api/health/`](http://127.0.0.1:8000/api/health/) の正常応答は `{"status":"ok","database":"ok"}` です。

この画面の起動にAPIキー、Ollama、音源は不要です。授業配布のOpenAI APIキーは、利用条件を確認したうえで実際にAPIが必要になった段階で扱います。

### 開発時の確認

```sh
.venv/bin/python backend/manage.py check
.venv/bin/python backend/manage.py test catalog otonavi
.venv/bin/python backend/manage.py migrate --check
.venv/bin/python backend/manage.py makemigrations --check
npm --prefix frontend run build
```

SQLiteファイルは `backend/db.sqlite3` に生成されます。開発サーバーを止めるには、各ターミナルで `Ctrl+C` を押します。

## 現在の状態

- リポジトリ：作成済み
- 講義PDF 7点：この準備作業で参照可能であることを確認済み
- 講義リポジトリ：資料、演習、コード、熊木さんの演習ブランチを確認済み
- 要件・設計：MVP方針4点は合意済み。個別の受入条件と設計詳細は準備Issueで検討
- プログラム：React・Django REST Framework・SQLiteで種類・カテゴリー検索、候補の理由、利用条件を表示。試聴は配布ファイルの取得・照合後に扱う
- 教員招待：保留
