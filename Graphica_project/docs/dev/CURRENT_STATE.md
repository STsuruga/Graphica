# 現在の作業状況(セッション間引き継ぎ用)

**新しいセッション(特にデスクトップアプリのクラッシュ後など、会話の続きが失われた状態)で
このプロジェクトの作業を再開する前に、まずこのファイルを読むこと。**
このファイルは常に「現在地」だけを保つよう、作業の区切りごとに上書きする運用にする
(過去の完了履歴を積み上げる場所ではない)。

- 完了履歴の詳細(いつ・何を・どう実装したか): トラック1(プラグインAPI拡張)は
  `docs/dev/PLUGIN_API_PROGRESS.md`、トラック2(GUIモダン化)は
  `docs/dev/GUI_MODERNIZATION_PROGRESS.md`(役割は同じ、対象トラックが異なるだけ)
- 全項目の通しナンバリング・チェックリスト: `docs/dev/roadmap.html`
  (Artifactとしても公開: https://claude.ai/code/artifact/3305056d-6417-4056-8899-b5e2bca0c553 。
  URLが失われていてもファイル自体がリポジトリにあるので、`DATA`配列の`true`/`false`を見れば
  完了状況が分かる)

## 現在地(2026-12-24): v2.9.0 を公開した

- ユーザーが、信頼性の見直しの第1弾を第2弾より先に公開すると決めた。中身は第1弾(PR #184〜#193)と「用紙に置いて確認」(PR #182)。
- PyPI と GitHub Releases(Windows のインストーラーと zip、macOS の zip)に公開済み。Windows 版を先に出し、macOS 版は後から足した
  (`RELEASE_CHECKLIST.md`)。
- **開発中のマージも、Mac が順番待ちなだけなら Windows の合格で進む(ユーザー決定)。** `test-windows` の3件と `install-check` が通り、Mac が
  まだ走っていないだけのときに限る。Mac は master で区切りごとに確かめ、本物の不合格が出たら次の項目より先に直す。Mac 版の公開は
  Mac のテストが通ってから。
- **AI 連携は保留中なので隠して出した**(`gui/ai_link/__init__.py` の `AVAILABLE = False`)。再開の手順は `docs/dev/AI_INTEGRATION_PLAN.md`。

## 並行(2026-12-24): 信頼性の見直しの第2弾(未リリース)。第1弾は v2.9.0 に入った

新機能より、結果が正しいことを優先する。45項目の一覧・進み・ユーザーの決定は信頼性ボード
(https://claude.ai/artifact/5y9jvZwdin2pEgArojHDDp 、db の `tasks` / `metrics` / `decisions`)にある。項目の番号は V-xx。

- **第1弾が全部入った時点は master の `7f2a9aa`**(小さな版を出すなら、ここから出せる)。第2弾は段階2の残りと V-16。
- **第1弾で済んだもの**(PR #184〜#193): V-01〜V-04(正しさを確かめるテストと「正解」の決まり)、V-11〜V-14(保存・日付・自動保存・閉じるときの確認)、
  V-15(2×2 などの開き直し)、V-21 の直線と多項式、V-24 の最小限(答えになっていないフィットを知らせる)。
- **テストの読み方**: `test_reliability_properties.py`(利用者の言葉で言える性質)と `test_fit_scales.py`(14モデル×単位)の
  `xfail(strict)` は、直す項目の番号が付いた「まだ正しくないもの」。直すと不合格になるので、そのとき印を外す。
  直線と多項式の正解は `tests/exact_least_squares.py`(分数で解く)。NIST の基準データは著作権があるのでリポジトリに入れず、
  手元のファイルと照合する(`scripts/check_nist_strd.py`)。フィットの計算を変えたら手で流す。
- **V-21 は全部済み**: 係数と Y の大きさをそろえて解く(`FitModel.units`)。14モデル×単位は 350/350、範囲・重み・外れ値に強い方法を
  付けても全部合う。NIST との照合は 60 通り中 57(桁が足りない 2、知らせた 1)。外れ値とみなす大きさが Y の単位で 1 のままなのは V-27。
- **V-22 済み**: 出発点は `core/fit_starts.py`(形を決める係数の候補をデータから作り、高さや底は直接解いて、よく合う順に並べる)。
  下向きのピーク 4/4、2成分指数 22/24 で黙った誤り 0。
- **V-23 済み**: 出発点を最大6つ試して、いちばん合う答えを採る。2成分指数は率だけを動かす解き方で出発点を磨く(24/24)。
  自由な式は、1次で入る係数を式から見分けて直接解く。プラグインの関数は、プラグインの初期値だけ(今までどおり)。
- **V-24 済み**(AI 連携の返事に入れる分だけ保留): 判定は `core/fit_quality.py`。「誤差が値より大きい」は、誤差の分だけ動かすと曲線が
  データの幅より大きく変わる係数だけ(0 に近い切片や中心は知らせない)。保存済みの結果には新しい理由は付かない。
- **V-26 済み**: `sigma_kind`(`absolute` / `relative`)・`chi_squared`・`degrees_of_freedom` を、重み付きのときだけ `fit_result` に保存する。
  `sigma_kind` の無い古い結果は「大きさをそのまま」だが、文は前の版のまま出す。
- **V-27 済み**: `core/robust_scale.py`。外れ値とみなす大きさ = 残差のばらつき(中央値から)の 1.345 倍。釣り合うまで解き直す。係数の誤差は
  Huber の漸近式(scipy の値は、外れ値の扱いしだいで大きくずれる)。`outlier_cutoff` を `fit_result` に保存する。
- **V-28 済み**: 標準の擬似フォークトを新しい ID `pseudo_voigt_fwhm`(幅 w = 半値全幅)で足した。古い式は `pseudo_voigt` のまま「旧定義」。
  前の版の表示名「擬似フォークト関数 (…」は、ID が無くても旧定義に当たる(表の順)。多峰の成分も同じ ID。
- **V-25 済み**: `core/fit_curve.py`。等間隔 200 点 + データの点 + 曲がりの大きい所(最大 5,000 点)。関数にはいつも全部の点を渡す。
- **V-29 済み**: `fit_models.read_formula()` が式を AST で読み、`FitDialog` が係数の一覧を出す。前の版が保存した余分な係数 `e3` は、
  `evaluate_saved_fit()` が保存した係数の名前で計算するので、曲線は変わらない。
- **V-2B 済み**: `gui/widgets/number_field.py` の `NumberField`(桁を決めない `QDoubleSpinBox`)。フィットの2つの窓だけで使う。
  ピーク検出・区間積分・正規化・補間の欄は、小数4〜6桁のまま(まだ直していない)。
- **V-2A 済み**: `core/peak_components.py` が、保存した係数と共分散から成分ごとの量と誤差を求める(`fit_result` には保存しないので、
  前の版の結果でも出る)。成分の曲線は別のデータセット(履歴の操作名 `multi_peak_component`)。係数の表は `gui/widgets/fit_param_table.py`。
- **V-2C 済み**: `core/fit_report.py` が、係数・成分の量・条件の一覧を作る(CSV・「方法」の文・下のパネルの表が使う)。除外した点が
  あるときだけ `excluded_points` を `fit_result` に保存する。履歴パネルの1行は短いまま。
- **次**: 第2弾はこれで全部。段階3〜5 は下と、ボードを見る。版の公開と番号はユーザーの指示を待つ。

## 段階5(2026-12-24): 読み間違いを知らせる(V-51〜V-55)

信頼性ボードの段階5。PR #224・#226・#228・#229 と、V-55 の PR。決められないものは既定を変えず、列を選ぶ窓の赤い文字で知らせて選んでもらう。

- **読み方の選択は `Dataset.source_read_settings`** に入る: `unnamed_columns`(V-51)・`date_order`(V-52)・`number_style`(V-53)・
  `column_types`(V-55)。今までと同じ読み方のときは保存しない。読み込みと再読み込みは `workers.interpret_columns()` で当て、
  列を選ぶ窓は `_apply_type_overrides()` で、いつも読んだままの表(`_read_df`)から変換する。
- **列の数**(V-51): `gui/column_alignment.py`。見出しより列の多い表は、左端に見出しが無いとみなす(R の表が読める)のが既定。
- **日付**(V-52): `core/date_reading.py`。1つの列は1つの順番。どちらとも読めるときの既定は 月/日/年。
- **数値の文字**(V-53): `core/number_reading.py`。選ばれるまでは文字のまま。
- **セルの編集**(V-54): `core/cell_value.py`。列に合わない文字は断る。型が変わる編集は、取り消しで型も戻す。
- **除外の引き継ぎ**(V-55): `core/row_matching.py`。値がすべて同じ行にだけ引き継ぐ(行番号では引き継がない)。

## 段階3(2026-12-24): ピーク・積分・前処理の値(V-31〜V-37)

信頼性ボードの段階3。PR #220〜#223・#225・#227 と V-37 の PR。番号ごとの中身と、値が変わる条件は CHANGELOG の「未リリース」にある。

- **X が往復するデータは `core/sweeps.py` で区間に分ける**(V-31・V-36)。X の順に並べ替える計算を足すときは、これを通す。
  積分と位置合わせも分ける(V-38)。フィットは分けず、行きと帰りの値が違うときだけ `mixed_sweeps` で知らせる。
- **重なったピーク**(V-32)は谷で区切った値で、幅は狭めに出る。結果の窓で知らせて多峰フィットへ案内する(ユーザー決定)。
- **ピーク検出と ALS の最初の値はデータから決まる**(V-33・V-37)。検出は `suggest_peak_settings()`、ALS は `suggest_als_smoothness()`。
- **欠けのある2Dマップ**(V-37)は `Dataset.grid_keep_gaps` で分ける。古いファイルは False のままで、見た目が変わらない。
- 期待値を式から作ったテストは `tests/test_peaks_and_preprocessing.py` と `tests/test_peak_areas.py`。

## 段階4(2026-12-24): 図をデータどおりに描く(V-41〜V-49)

信頼性ボードの段階4。PR #209・#211・#213〜#219。番号ごとの中身は CHANGELOG の「未リリース」にある。

- **画面の間引きは2段**(V-42、`gui/rendering/thinning.py`): 描くときに全体を間引き、`draw()` の直前に表示範囲を見て、足りなければ
  そのデータセットの部品だけを入れ替える。保存・コピー・一括出力は最初から全部の点(V-41)。**印刷とレポートは今も画面の図をそのまま使う**
  ので、点の多い線は画面と同じ間引き方になる(見えている範囲が2万点以下なら全部の点)。
- **余白は新しい図だけ**(V-44、決定 d4): 設定 `y_autoscale_margin` の既定は False(古いファイル)、欄の最初の値はオン(新しい図)。
  テンプレートはこの設定を変えない。
- **並べた棒**(V-45、決定 d6)は `core/bar_layout.py` で場所を決め、`canvas.bar_slots` に入る。`data_to_display()` / `display_to_data()` が
  そのずらしも扱う。C-504 の残り(積み上げ・横棒)は除外のまま。
- **Python スクリプト**(V-47)は、同じに描けないものがあれば断る。データの描き方を足したら、`tests/test_script_matches_screen.py` に
  図を1つ足すか、`_unsupported_in_dataset` に断る条件を足す。
- **プラグイン API 2.4**(V-49、#175): `ctx.set_x_axis_inverted()`。NMR パック(P-310)が使えるのは、これが入った版の公開後。

## 以前の現在地(2026-12-24): 用紙の上で書き出しの大きさを決める窓を足した(PR #182、未公開)

- 「エクスポート」タブの「用紙に置いて確認」(`gui/page_preview.py`)と「文字も一緒に縮める」。ユーザーが触って OK を出し、master に入れた。
  CHANGELOG の「未リリース」に記載。**次の版の公開はユーザーの指示を待つ。**
- 縮めた書き出しは `save_figure(scale=)`。PDF は matplotlib の内部(`PdfPages._ensure_file` と `PdfFile.newPage`)を継いでいるので、
  matplotlib の対応範囲を広げるときは `tests/test_export_scaled.py` を確かめる(3.10 と 3.11 で確認済み)。
- 分かったこと: 特性テストの `test_startup_window[ja-light]` は、この PC では master でも落ちることがある(`-k startup_window` のように、
  プロセスの最初に動くと、コンボの一覧の `doScroll` の部品が増える)。全テストでは通る。基準を作り直すときは混ぜないこと。

## 並行(2026-12-24): AI 連携(MCP)の第1段(見た目の調整)を作った(未リリース)

- AI に言葉で指示して Graphica を動かす機能。仕様・確かめたこと・残りの段階は `docs/dev/AI_INTEGRATION_PLAN.md`、実装の要点は `CLAUDE.md` の
  「AI integration」の節。開発は専用のチャットで行う。既定はオフ。
- **まだ確かめていないこと**: 本物の AI が操作を呼ぶところ、Mac、Claude のデスクトップアプリ・Gemini・Codex での動作。公開の前にユーザーに試してもらう。
- **次**: 第2段(データの読み込みと作図、画像の書き出し)。始める前に仕様をユーザーと決める。版の公開はユーザーの指示を待つ。
- 試作のコードはローカルのブランチ `proto/ai-mcp` だけにあり、master には入れない。

## 以前の現在地(2026-12-24): v2.8.0 と v2.8.1 を公開した

- どちらも GitHub Releases(Windows のインストーラーと zip、macOS の zip)と PyPI に公開済み。v2.8.1 は Windows 版を先に出し、macOS の
  テストと作成が通ってから `Graphica-macos.zip` を足した。
- プラグインの P-116 データシート v1.0.0 と P-310 NMR パック v0.1.0 も公開し、`docs/plugin_index.json`(新しい版の知らせの元)に載せた。
- v2.8.0 のタグの `test-macos (2)` は失敗のまま。v2.8.1 の公開後に走ったので、起動時の更新の確認が本物の GitHub から「新しい版あり」を
  受け取り、ダイアログを開こうとした。テスト中は通信しないようにした(`tests/conftest.py` の `no_network`)。
- 起動の約 1.5 秒後に閉じると、まれに終了コード 0xC0000409 で落ちた(P-310 のチャットが発見)。更新の確認のタイマーが、閉じたあと
  アプリが終わるまでの間に届き、始めたスレッドが動いたまま破棄されていた。閉じ始めた窓(`PlotterApp._closing`)では始めないようにした。
  CHANGELOG の「未リリース」に記載。**次の版の公開はユーザーの指示を待つ。**
- **解決(V-17): CI のテストがまれにプロセスごと落ちる件(2026-12-24 に3回)。** 原因は PySide の控えの取り違え。中身のあるレイアウトを
  `addLayout()` で組み込むと、PySide が項目(`QWidgetItem`)の Python 側の控えを作り、レイアウトが消えるまで持ち続ける。部品を別の場所へ
  移すと Qt は項目を解放するが控えは残り、同じ大きさ(88 バイト)の `QWidgetWindow` が同じ番地に作られると、`windowHandle()` が
  `QWidgetItem` を返す。CI の記録と同じ形を、小さな PySide だけのプログラムで再現した(控えを捨てると 0 件)。落ちるところまでは再現していない。
  - 直し: `gui/layout_wrappers.py` の `forget_layout_items()` を `setupUi()` の直後に呼ぶ。`tests/test_layout_wrappers.py` が、解放済みの
    場所を指す控えが残らないことを見る(Windows のみ)。
  - 実際のアプリでも起こりうる作りだった(窓1つにつき1件、閉じるまで残る)が、タブ3つで小さな窓を約119万回作っても 0 件で、ごくまれ。
  - また同じ落ち方をしたら、`run_tests_chunked.sh` が出す「落ちる前に失敗していたテスト」から読む。

## 以前の現在地(2026-12-24): 書き出しとコピーを指定した大きさどおりにした(PR #176、v2.8.1 で公開済み)

- 保存・コピー・バッチは `export_settings.save_figure()` に統一。`bbox_inches='tight'` をやめ、図の大きさぴったりに書き出す。はみ出すものが
  あるときだけ `exact_output_frame()` が図を縮めて整え直し、終わったら戻す。印刷・色覚シミュレーション・実験レポートは tight のまま。
- PNG と SVG は、文字をパスにした SVG をブラウザで描いて比べ、線・点・凡例・2D マップ・ダークモードで一致した。残る違い:
  文字をテキストのまま残す SVG(既定)は開くソフトのフォントで字形が変わる。「枠の外を切り落とす」の SVG は、マスクを使わないので
  太い線が線幅の半分だけ枠からはみ出す(前から)。
- CI の特性テストの画素のまれな不一致は、AMD の Zen 5 のランナーだけで起きる揺れだった。基準を作った機械以外では許容差で比べる(PR #174)。

## 以前の現在地(2026-12-24): v2.8.0 のリリース準備(公開済み)

- 入るもの: プラグインのデータを .gra に保存(プラグイン API 2.3、PR #170)、見出しの行が無いファイルの読み込みと列名の書き換え(PR #171)、
  CSV の日付の列(PR #172)。
- リリース準備はユーザーの指示(2026-12-24)。CI が通ったらタグを打って公開まで進める(ユーザーの指示、2026-12-24)。
- 12-23〜24 は GitHub の macOS の実行環境が混雑し、テストが始まらないまま 15 分で取り消されることが続いた(annotation は
  「The job was not acquired by Runner of type hosted」、ステップ 0 件)。`gh run rerun <id> --failed` で流し直す。ユーザーの指示で、
  master の macOS の結果を待たずに準備を始めた。**タグを打つ前に macOS のテストとパッケージ作成が通ったのを確かめること**
  (`Graphica-macos.zip` は package-macos の成果物)。
- **公開した後**: P-116 データシート(プラグイン開発ハブ)の開発を始められる(API 2.3 の入った PyPI 版でテストする)。

## 以前の現在地(2026-12-23): CSV の日付の列が、列の選択の画面で文字に戻る問題を直した(PR #172、マージ済み)

- 列の選択の画面(`ColumnPreviewDialog._reload_csv_preview()`)の読み直しにも `parse_date_columns()` を当て、`read_data_file()` と
  列の型をそろえた。「列の型を確認」での上書きは、日付にする前のファイルの文字から変換する(文字列を選ぶと元の表記のまま)。
- 貼り付け(`read_pasted_text()`)は最初から日付にしていない(今回も変えていない)。型の上書きは `source_read_settings` に残らないので、
  「文字列」を選んだ日付の列は「元ファイルから再読み込み」で日付になる(前から)。
- CHANGELOG の「未リリース」に記載。**リリースはユーザーの指示を待つ。**

## 以前の現在地(2026-12-23): 見出しの行が無いファイルの読み込みを足した(PR #171、マージ済み)

- worktree `dev\Graphica\Graphica-headerless` で作業。CHANGELOG の「未リリース」に記載。画面はユーザーが確認済み。**リリースはユーザーの指示を待つ。**
- ユーザーの決定: 1行目がすべて数値なら自動で見出し無し(CSV・テキスト・Excel・貼り付け)、列名は「列1」「列2」…、
  列の選択の表の見出しをダブルクリックして列名を書き換えられる。数値を見出しにした表は「ヘッダー行」を 1 に戻す。
- `Dataset.source_read_settings`(既定 None)に、列の選択で変えた読み方を残し、「再読み込み」が同じ読み方をする。

## 以前の現在地(2026-12-23): プラグインのデータを .gra に保存する窓口(プラグイン API 2.3)を足した(未リリース)

- P-116 データシート(Excel 互換の表計算、プラグイン開発ハブで計画中)のための本体側の準備(ユーザー決定、2026-12-23)。
  `ctx.project_data()` / `set_project_data()` / `on_project_saving()` / `on_project_loaded()`。説明は `docs/plugin_development.md` の
  「プロジェクトにデータを保存する」、仕組みは `CLAUDE.md` の「Plugin data in the project file」。
- シートだけでグラフの無いタブも、未保存の変更として確認する。
- **P-116 の開発は、この変更が入った版の公開後**(プラグインは PyPI 版でテストする。それまでは `pip install -e` で試せる)。
  CHANGELOG の「未リリース」に1件。**リリースはユーザーの指示を待つ。**

## 以前の現在地(2026-11-26): v2.7.0(長い名前の見切れ・第2Y軸の目盛・枠の外の切り落とし)を公開した

- **v2.7.0 を公開済み**(タグ `v2.7.0` = `783f4de`、PR #168)。PyPI に `graphica-plot` 2.7.0(wheel・sdist)、GitHub Releases に
  `Graphica-2.7.0-setup.exe`・`Graphica-windows.zip`・`Graphica-macos.zip`(zip 2つに `LICENSE` と `THIRD_PARTY_LICENSES.md`)。
  `update_check` は 2.6.1 から v2.7.0 を更新ありと判定し、3つの添付と SHA-256 を拾う。
- **CI の `exports/plot_pdf.bytes` が master のままでも一致しなくなった**(GitHub の Windows の実行環境の更新で、PDF に埋め込む
  OS の字形が変わった。workflow_dispatch で master を流して確認)。PDF のバイト列は基準を作った機械でだけ比べるようにした
  (`check_file_hashes(..., embeds_system_fonts=True)`)。画素のまれな不一致(対数軸・ヒートマップ)は今回も1回出た(流し直しで通過)。
- ユーザーの依頼3件(PR #168)。
  - 長いデータセット名でインスペクタの中身が右に伸びて見切れていた: 見出しの名前ラベルが名前の幅を最小の幅として主張していた。
    `widgets/ElidedLabel`(幅に収まらない分を「…」、全文はツールチップ、text() は全文)を、名前を出すラベル全部に使う。
  - 第2Y軸の「目盛を表示」「目盛の数値を表示」(キー `y2_ticks_visible` / `y2_tick_labels_visible`、既定オン)。
  - 「枠の外を切り落とす(SVG/PDF)」(キー `crop_outside_frame`、既定オフ): **最初はマスクを外すだけの作りにしたが、ユーザーの
    意図は「PowerPoint で図形に変換しても枠の外に出ない」だった**(変換はクリッピングマスクを捨てる)。
    `export_settings.outside_frame_cropped()` が書き出す間だけ、線は枠の縁で切り(Liang–Barsky)、点は枠の外を除き、多角形と棒は
    枠の形に切り取ってマスクを使わない。2D マップなどはマスクのまま。抜けたら元に戻す。
- 名前のラベルが縮めるようになって窓の最小幅が小さくなり、特性テストの 1100px の窓(最小幅より狭い)の画面の図の大きさが変わった
  (exports の canvas_size_after とコピーの画像)。書き出しの描き方は変わらない。インスペクタの幅(361px)は
  `test_properties_dock_has_no_horizontal_scrollbar` が守る(長い欄の名前で一度落ちた)。
- **残り**: macOS 実機の確認、統合ブランチの片付け(ユーザーの判断待ち)、CI の特性テストの画素のまれな不一致の調査(タスクの提案中)、
  Wiki に新しい欄(第2Y軸の目盛・切り落とし)を書き足す。

## 以前の現在地(2026-10-31): v2.6.1(macOS で目盛のフォント・色のボタンが押せない)を公開した

- **v2.6.1 を公開済み**(タグ `v2.6.1` = `6099753`、PR #166)。PyPI に `graphica-plot` 2.6.1(wheel・sdist)、GitHub Releases に
  `Graphica-2.6.1-setup.exe`・`Graphica-windows.zip`・`Graphica-macos.zip`(zip 2つに `LICENSE` と `THIRD_PARTY_LICENSES.md`)。
  `update_check` は 2.6.0 から v2.6.1 を更新ありと判定し、3つの添付と SHA-256 を拾う。master の CI は特性テストの画素の不一致
  (ヒートマップ)で1回落ち、流し直しで通った(3回目)。
- ユーザーの報告「Mac 版で目盛のフォントと色のボタンが効かない」を直した(PR #166)。画面の組み立てで捨てた部品(欄の差し替えの
  仮の部品、データセットのページの古い入れ物・区切り線)を `deleteLater()` だけで捨てていて、消えるまで親の左上に見えたまま残り、
  下の部品のクリックを受け取っていた。「目盛」の節では「目盛の太さ」のスライダーの仮の部品が最初の行(フォント・色)に重なる。
  Windows ではループが回るとすぐ消えるが、macOS では残っていたとみている(実機での確認はユーザー待ち)。
  `builders/common.discard_widget()` で先に隠す。`test_inspector_polish.py` がループ前の置き去りを見張る(macOS のメニューバーは除く)。
- 特性テストの ui の golden を作り直した(捨てた部品の visible が false になっただけ)。**`update_characterization.py -k` で一部だけ
  作り直すと、隠れたコンボの一覧の中の部品の有無が実行順で変わって合わなくなる** — 全体で流すこと。
- 公式サイトの見出しのキャッチフレーズを外した(ユーザーの指示、PR #165)。
- **残り**: macOS 実機の確認、統合ブランチの片付け(ユーザーの判断待ち)、CI の特性テストの画素のまれな不一致の調査(タスクの提案中)。

## 以前の現在地(2026-10-24): v2.6.0(手直しリスト・画面の動き・プラグイン API 2.2)を公開した

- **v2.6.0 を公開済み**(タグ `v2.6.0` = `666ccb0`、準備 PR #159、直前の修正 PR #160・#161)。PyPI に `graphica-plot` 2.6.0(wheel・sdist)、
  GitHub Releases に `Graphica-2.6.0-setup.exe`・`Graphica-windows.zip`・`Graphica-macos.zip`(zip 2つに `LICENSE` と `THIRD_PARTY_LICENSES.md`)。
  `update_check` は 2.5.0 から v2.6.0 を更新ありと判定し、3つの添付と SHA-256 を拾う。
- 中身: ユーザーの「手直しリスト」(Artifact https://claude.ai/artifact/5wJ8XHD3aiA81C5QrretS1 、状態は db の `tasks`。済み A01〜A11・B01〜B10・
  F00・F01・F03・F04・F06、見送り F02・F05・F07)、画面の動き(`gui/motion.py`、設定 `ui_animations`、offscreen では常に止める)、
  プラグインのパネルの部品 `graphica.plugin.ui`(API 2.2)。
- 公開の直前に、Wiki の画像を撮り直していて見つけた2つを直した: 「フィット結果を表示」の窓の残差の「残差」が豆腐(#160)、
  シンプルからアドバンスドに戻すと線のデータセットで枠線の太さのスライダーだけ残る(`SliderSpin.setVisible`、#161)。
  スタートアップ画面の「はじめの一歩」の文言も今の画面に合わせ、`scripts/screenshot_ui.py` は動きを止めてから撮る。
- **Wiki を v2.6.0 の画面に書き直した**(17ページ。≡ のメニュー、左端の帯、インスペクタの節、エクスポートのタブ、下のパネル、
  シンプル/アドバンスド、インストーラー・`.gra`・pip、更新。画像はダイアログを含めて撮り直し)。
- CI の特性テストの描画の画素が、Windows で2回だけ基準と違って落ちた(#158 でヒートマップ・対数軸、master の 666ccb0 で `rendering[dark]` の対数軸)。どちらも流し直しで通り、同じコードの PR の CI と手元では通る。原因の調査はタスクの提案に出した(ユーザーの判断待ち)。
- プラグイン開発ハブの P-316・P-901・P-805 に API 2.2 の対応を書き、P-316・P-901 の作業の提案を出した(どちらも作業中)。
- **残り**: macOS 実機の確認、統合ブランチの片付け(ユーザーの判断待ち)。

## 以前の現在地(2026-10-14): v2.5.0(新しい画面の手直し)を公開した

- **v2.5.0 を公開済み**(タグ `v2.5.0` = `8e40e8f`、PR #156)。PyPI に `graphica-plot` 2.5.0(wheel・sdist)、GitHub Releases に
  `Graphica-2.5.0-setup.exe`・`Graphica-windows.zip`・`Graphica-macos.zip`(zip 2つに `LICENSE` と `THIRD_PARTY_LICENSES.md`)。
  `update_check` は 2.4.0 から v2.5.0 を更新ありと判定し、3つの添付と SHA-256 を拾う。
- PR の CI で `test-macos (2)` が記録なしでキャンセルされた(ランナー側)。流し直しで通った。手元のフルスイートでは
  `test_named_colors`/`test_notify` の組でアクセス違反が1回あったが、単独・coverage 付きで計5回再現しなかった。
- ユーザーが v2.4.0 の画面を使って出した指摘を、ブランチ `fix/toolbar-narrow-and-kbd-hint` でまとめて直した(CHANGELOG の v2.5.0)。
  上部バー(「アドバンスド」のスイッチ・検索を右に固定・エクスポートはアイコン・クイックアクセスは ★ の一覧)、グラフのカードの
  レイアウトのポップアップ(行数・列数・軸の共有・自由配置を「軸」タブから移した)、「軸 › ラベル/書式」の節分け
  (`gui/builders/axis_format_sections.py`。グリッドとカラーバーは見出しのスイッチ)、グラデーション・ウォーターフォールの見出しのスイッチ、
  スイッチ・スライダー・セグメント(丸い枠)への置き換え、コンボの一覧の角丸(`theme.install_rounded_combo_popups`)、
  インスペクタ 340 → 372px。見た目を変えたので特性テストの golden を作り直した。
- ユーザーは手元で起動して確認し、「現段階の内容でリリース」を指示。macOS 実機の確認は今回もまだ。
- **残り**: macOS 実機の確認、ユーザー向け Wiki の更新(今度でいい)、統合ブランチの片付け(ユーザーの判断待ち)、
  「軸」タブの節の開閉を次の起動で覚えるか(必要なら足す)。

## 以前の現在地(2026-10-13): v2.4.0(GUI 刷新・プラグインの更新)を公開した

- **v2.4.0 を公開済み**(タグ `v2.4.0` = `34f27a9`、準備 PR #154)。PyPI に `graphica-plot` 2.4.0(wheel・sdist)、GitHub Releases に
  `Graphica-2.4.0-setup.exe`・`Graphica-windows.zip`・`Graphica-macos.zip`(zip 2つに `LICENSE` と `THIRD_PARTY_LICENSES.md`)。
  リリースノートは CHANGELOG の節と、インストールの表(メニューの場所を新しい画面の ≡ / ⚙ に直した)・macOS 未署名の案内・ライセンス。
- `update_check` が v2.4.0 と3つの添付・SHA-256 を拾い、2.3.0 からは更新ありと判定することを確認した。サイトも新しい画像で公開済み。
- macOS 実機の確認の前に出すことはユーザーが了承(確認は後で)。
- 準備 PR の途中で、スタイルの `pixelMetric` / `drawPrimitive` が渡された部品の型を確かめずに `property()` を呼んでいたのを直した
  (CI でまれにプロセスごと落ちる・例外が連鎖するのが刷新の後に2回出たため。PySide が消えた QWidgetItem の器と取り違える症状)。
  master の CI の `app_settings/written_by_preferences` は、ステータスバーの知らせ(3秒)が記録の前に消える時間依存で1回落ち、流し直しで通った。
- **残り**: macOS 実機の確認、ユーザー向け Wiki の更新(今度でいい、とのこと)、master に入り済みの統合ブランチ
  `feature/gui-redesign`・`docs/gui-redesign-plan` の片付け(ユーザーの判断待ち)。

## 以前の現在地(2026-10-12): GUI 刷新を master に入れ、プラグインの自動更新を作った

- **GUI 刷新は master に入った**(#152、PR 0〜9 は #141〜#151)。`build.yml` から統合ブランチの行は外した(プラグイン更新の PR)。
  CHANGELOG の「未リリース」に GUI 刷新とプラグインの更新。**リリースはユーザーの指示を待つ。**
- **プラグインの更新**(ユーザーの決定: 知らせて1クリック、更新元は本体リポジトリの一覧): `core/plugin_updates.py`・
  `gui/plugin_update_flow.py`・`docs/plugin_index.json`。一覧は master の raw から読むので、master に入るまで実機では効かない。
- **残り(ユーザー)**: macOS 実機の確認(後で、とのこと)。ユーザー向け Wiki の更新は了承済みだが「今度でいい」(画像の撮影スクリプトは
  セッションの scratchpad にだけある。旧画面の写真 15 枚前後と、メニューバー・ツールバー・ドックの説明が約 300 か所)。
- プラグイン開発ハブに連絡済み(P-901 カラースタジオ: 下のボタンが 280px に入らない、P-316 MS: パネルが空でウィンドウを開く作り)。
  ハブの API 早見表のパネルの置き場所と、最初のリリースで `docs/plugin_index.json` に1行足す手順も書いた。
- 刷新の前の記録は下の節。

## 以前の現在地(2026-10-12): GUI 刷新を統合ブランチ `feature/gui-redesign` で始めた

- **まず `docs/dev/GUI_REDESIGN_PLAN.md` を読むこと。** 決まったこと・PR の順番(0〜9)・進み具合の表がある。
  計画の全文と再現する見本は `docs/dev/mockups/gui_redesign/`(`plan.html`・`final_lite_advanced.html`)。
- **ブランチ**: 統合ブランチ `feature/gui-redesign`(master `d21c238` から)。各 PR はこのブランチに向け、CI が通ればマージしてよい。
  **`feature/gui-redesign` → `master` はユーザーの最終確認と了承の後だけ**(大きな変更なのでユーザーが指示)。
  統合ブランチの最初のコミット `6abcefc` で `build.yml` の `pull_request.branches` に統合ブランチを足した(master へ入れた後に外す)。
- 見た目・配置を意図して変えるコミットは、ゴールデンを作り直してよい(コミットを分け、本文に画面の何が変わったか)。CLAUDE.md にも追記。
- master 側は v2.3.0 公開後の待機のまま(下の節)。刷新の途中で master に入った修正は、区切りごとに統合ブランチへ取り込む。

## 以前の現在地(2026-10-12): v2.3.0 を公開した

- **v2.3.0 を公開済み**(タグ `v2.3.0` = `ebdb964`、準備 PR #139)。PyPI に `graphica-plot` 2.3.0(wheel・sdist)、GitHub Releases に
  `Graphica-2.3.0-setup.exe`・`Graphica-windows.zip`・`Graphica-macos.zip`(zip 2つに `LICENSE` と `THIRD_PARTY_LICENSES.md`)。
  リリースノートは CHANGELOG の v2.3.0 の節と、インストールの表・macOS 未署名の案内・ライセンス(前回と同じ形)。
- `update_check` が 2.2.1 から v2.3.0 を見つけ、インストーラー・zip・macOS の添付と SHA-256 を拾うのを確認した。
- 版の付け方: 新機能を含むので 2つ目の数字を上げた(ユーザーは最初 v2.2.2 を想定していたが、説明して v2.3.0 で合意)。
- リリースの流れ: ユーザーが「最後まで続けて進めてよい」と言ったので、タグ・PyPI・リリースを段ごとに止めずに進めた
  (各段の成功は確認。CI の成功はユーザーの「終わった」で確認)。
- 次: 利用者からの報告を待つ。確かめていないもの: macOS 実機での軸の上のホイールの拡大量(#108)、v2.3.0 の Mac 版の起動。

## 以前の現在地(2026-10-12): マーカーの欄の整理・スピンボックス・空の軸・最後のタブをマージした

- **状態**: master は #136・#137 と、この引き継ぎの PR のマージ。途中の作業・未マージの PR・未コミットの変更は無い。
  CHANGELOG の「未リリース」に新機能2・改善4・修正2。**リリースはユーザーの指示を待つ。**
- **#133 マーカーの選択肢**: 形の欄は表示が名前(「円」「三角(上)」…、`dataset_bindings.MARKER_CHOICES`)、保存値は選択肢のデータ
  (matplotlib の記号。表に無い記号は選択肢を足して保つ)。形・大きさの欄も `NON_MARKER_PLOT_TYPES`(Line・Area・Bar・Step)では隠す
  (プラグインの種類は出す)。テストで形を選ぶときは `findData('o')` で選ぶ(表示の文字は言語で変わる)。
- **#134 スピンボックスに小数を打てない(ユーザー報告)**: 1文字ごとの反映のあと `update_ui_state()` が欄を書き直し("0" → "0.00")、
  続きが入らなかった。プロパティのドック(`control_dock_widget`)のスピンボックスは全部 `setKeyboardTracking(False)`
  (`PlotterApp.__init__` の指数表記の設定の直後)。新しくドックにスピンボックスを足すときは、それより前に作れば自動で対象になる。
- **#135 データが無くなった軸の範囲**: `cla()` は dataLim を残すので、`_redraw_single_axis_no_draw` で `cla()` のあとに `relim()`。
  全部の描き直しと同じ空の範囲(±0.05)になる(前の範囲を残す方には合わせなかった。開き直したときと一致させるため)。
- **#136 最後のタブ(ユーザー要望)**: 最後のタブを閉じると、未保存の確認のあと先に空のタブを足してから閉じ(0枚にしない。メニューバーは
  各タブが持つ)、`_show_welcome_dialog(last_tab_closed=True)`。スタートアップ画面に「プロジェクトを開く...」(`open_project_requested`)。
  テストの偽の `WelcomeDialog` は `last_tab_closed` 引数と `open_project_requested` 属性が要る。
- **#137 CI の揺れ**: CI の `test_rendering[light/dark]` が時々落ちていた(master の 6d1e445 でも)。差は
  `annotations/axes[0]/position` の 0.724759333 ⇄ 0.7247593268 だけ(tight_layout の位置がランナーの CPU で相対 1e-8 揺れる)。
  `recorder.py` の許容差つきの比較で、キー `position` だけ `LAYOUT_REL_TOL`(1e-6)にした。同じ揺れが別のキーで出たら `LAYOUT_KEYS` に足す。
  **master の CI も、マージのあとに失敗が無いか見る**(今回は #131 のマージ後の失敗に気づくのが遅れた)。
- **ユーザー判断**: ウォーターフォールのオフセットを「図の高さに対する割合」で指定する機能は要らない(図どうしで間隔をそろえたいときは
  Y 軸の範囲の幅をそろえる)。
- **スタートアップ画面の開き方**: ファイル ▸ スタートアップ画面...(ユーザーに聞かれた)。
- **残りの候補**: 確かめていないもの: macOS 実機での軸の上のホイールの拡大量(#108)。ログの 9/27 の「破線の描画で
  dash list must be positive」は古い版のもので、今の版では再現しなかった(線幅 0 の破線・グリッドで試した)。

## 以前の現在地(2026-10-11): マーカーの書式とラベル入力の改善をマージした(未リリース)

- **状態**: master は PR #131 のマージ(`6d1e445`)。途中の作業・未マージの PR・未コミットの変更は無い。
  CHANGELOG の「未リリース」に2件。**リリースはユーザーの指示を待つ。**
- **PR #130 マーカーの塗り・枠線・形**(ユーザー判断: 塗り・枠線・形の追加。マーカーだけの透明度は見送り):
  - `Dataset` に `marker_fill`('solid' / 'hollow' / 'color')・`marker_face_color`・`marker_edge`('same' / 'color')・
    `marker_edge_color`・`marker_edge_width`(既定 1.0 = matplotlib の既定)。
  - `core/marker_style.py` が matplotlib の引数にする(描画・平滑化の Line+Scatter・Python スクリプトの書き出しが共有)。
    **既定では引数を足さない**ので、既存の見た目と書き出すスクリプトは不変(画素の基準も不変)。
  - 値で色分けする種類(Density / Z-Color)は塗りを色の対応が受け持つので「色を指定」を選べず、白抜きは描いたあとに
    `set_facecolor('none')`・`set_edgecolor(None)` で色の対応を枠線へ移す(c と facecolors を一緒に渡すと c が勝つ)。
  - `+` `×` などの線だけの形は、scatter が塗りの色で線を引くので白抜きにしない(`UNFILLED_MARKERS`)。
  - 欄は基本スタイルの節の末尾(`build_marker_style_controls`)、出し入れは `property_panel.update_marker_controls_visibility`。
    形の選択肢に `< > p h * + x .` を足し、選択肢とデータセット一覧のアイコンに形を描く(`dataset_style_icon.marker_painter_path`)。
  - `README.md` を変えたら `Graphica_project/README.md` の複製もそろえる(`test_packaging` が見る)。
- **PR #131 ラベル入力**: 改善候補「題・軸ラベルの入力で1文字ごとに全体を描き直す」は、題と X・Y 軸ラベルがすでに
  編集ダイアログの確定で1回だけ反映する形になっていた。残っていた第2Y軸ラベルとカラーバーのラベル
  (10万点×3系列で1文字あたり約1.5秒)を、Enter かフォーカスを外したときに1回だけ反映するようにした
  (`gui/binding.py` の `typed_text` / `connect_typed_text`。打ち込みは `isModified()` で見分け、プログラムからの setText はすぐ反映)。
- **残りの改善候補(未着手)**: データが無くなった軸(全部非表示、描画先を戻したあと)の範囲が、描き直しの経路で違う(下の節)。
  確かめていないもの: macOS 実機での軸の上のホイールの拡大量(#108)。
- **CI の待ち方(再確認)**: デスクトップアプリの Code タブでは、Claude は CI を自分でポーリングしない(アプリの指示)。
  9月の頃のセッション(#76 など)は `gh pr checks` で待っていたが、アプリの指示が変わった。監視(Auto-fix)は失敗・コンフリクト・
  レビューコメントでしか起こさないので、成功はユーザーに「終わった」と言ってもらってから `gh pr checks` で確かめてマージする。
  ユーザーが自分で待たせたいときは、ターミナルの Claude Code(CLI)のセッションならこの指示が無い。
  監視のスイッチは、ユーザーに頼まれたので今回は PR ごとに入れた(セッションに結び付く PR ごとに `set_monitor` し直す)。

## 以前の現在地(2026-10-11): v2.2.1 公開後の待機(引き継ぎ)

- **状態**: master は PR #128 のマージ(`470d08c`)。途中の作業・未マージの PR・未コミットの変更は無い。
  次は利用者からの報告待ち。ユーザーの指示があるまで新しい作業は始めない。
- **フォルダ**:
  - 前のセッションは worktree `dev\Graphica\Graphica-wheel`(master で detached・変更なし)で作業していた。
    もう使わないので、ユーザーが手で消してよい(消したら本体で `git worktree prune`)。
  - 本体 `dev\Graphica\Graphica` の master は `2ac1c26` で古い。使う前に `git pull` する。
- **改善候補(未着手、ユーザーの指示待ち)**:
  - 題・軸ラベルの入力で1文字ごとに全体を描き直す(大きなデータでもたつく)。
  - データが無くなった軸(全部非表示、描画先を戻したあと)の範囲が、描き直しの経路で違う(下の節)。
  - 確かめていないもの: macOS 実機での軸の上のホイールの拡大量(#108)。
- **運用で決まったこと・分かったこと(2026-10-10〜11)**:
  - **ユーザーへの文章はすべて日本語**(途中経過のひとこと・最終報告・表も)。前のセッションで英語に戻る失敗を何度も起こした。
  - PR のマージは下の「PR のマージの運用(2026-10-09)」のとおり。GitHub の自動マージは使わない合意なので、勝手に提案・設定しない。
  - **CI の待ち方**: Claude は CI を自分でポーリングしない(この環境の決まり)。アプリの CI 監視(PR の吹き出しのチェック)は、
    オンでも **CI の失敗・コンフリクト・レビューコメントでしか**セッションを起こさず、**成功の知らせは来ない**。
    なので PR を作ったら「CI が終わったら教えてください」と伝え、次に話しかけられたときに `ccd_pr get_status` で結果を見てからマージする。
    監視のスイッチ(auto_fix)は、ユーザーに頼まれたときだけ入れる。
  - 使用量の上限のあとの自動再開(auto-continue)はアプリ側の設定で、Claude からは見えず切り替えられない。
  - リリースの実際の手順は `docs/dev/RELEASE_CHECKLIST.md` の「実際の流れ」に書いた(v2.2.0・v2.2.1 で使ったもの)。
  - **表示の取り残しの点検の方法**(PR #125 で使った): 操作のたびに、(1) 画面の欄の有効/無効・表示・値を記録し
    (`tests/characterization/recorder.widget_tree`)、連動の処理(軸の設定パネルの `_refresh_*`・`property_panel.update_ui_state()`・
    `update_log_axis_notes`)を全部呼び直してもう一度記録して比べる、(2) 図の状態(`recorder.axes_state`)を記録し、`_update_plot()` で
    全部描き直してもう一度比べる。差が出たらその操作で通知か描き直しが抜けている。ウィンドウの大きさの変更は、余白を合わせ直すまで
    50 ms 待つ(`MplCanvas.RELAYOUT_DELAY_MS`)。

## 以前の現在地(2026-10-10): v2.2.1 をリリースした

- **v2.2.1 を公開済み**(タグ `v2.2.1`、準備 PR #126)。PyPI に `graphica-plot` 2.2.1(wheel・sdist)、GitHub Releases に
  `Graphica-2.2.1-setup.exe`・`Graphica-windows.zip`・`Graphica-macos.zip`(zip 2つに `LICENSE` と `THIRD_PARTY_LICENSES.md`、
  インストーラーはビルドのフォルダをまるごと入れる)。リリースノートは CHANGELOG の v2.2.1 の節と、インストールの表・
  macOS 版が未署名の案内・ライセンス(前回と同じ形)。
- `update_check.fetch_latest_release_info()` が v2.2.1 を最新として返し、3つの添付と SHA-256 を拾うことを確認した。
  **v2.2.0 のインストーラー版から、ヘルプ ▸ アップデートを確認 →「今すぐ更新」で 2.2.1 に上がることをユーザーが実機で確認した。**
- 次: 利用者からの報告を待つ。
- PR #124・#125 で直したもの:
  - 一覧のドラッグでの並べ替えが描画順(ウォーターフォールの段)に反映されていなかった。`QTreeWidget` のドロップは項目を
    取り出して入れ直すので `rowsMoved` が出ず、`_on_dataset_rows_moved` は一度も呼ばれていなかった(テストはこの関数を直接
    呼んでいたので気づかなかった)。一覧を `DatasetTreeWidget` にして、ドロップの後に `items_dropped` で合わせる。
  - 軸の設定のタブ(X軸 / Y軸 / ラベル/書式)をホイールで切り替えない(`builders/common.disable_wheel_tab_switching`)。
    ほかのタブ(プロジェクトのタブ、環境設定)は今までどおり。
  - 送られるべき通知・描き直しの点検(操作のあと、連動の処理を呼び直したり全部を描き直したりして変わるものを探した)。
    欄の有効/無効・表示は試した操作で問題なし。直したもの:
    - 行のマスクの Undo/Redo で描き直さず統計値も古い → `DatasetHost.push_masked_rows`(`SetMaskedRowsCommand` の `on_applied`)。
    - データエディタの編集で、一覧が選択なしだと描き直さない → `on_data_structure_changed` はいつも描き直す。
    - 1つの軸だけの描き直しとキャンバスの大きさの変更で余白(tight_layout)を合わせ直さない → `MplCanvas._fit_layout`。
    - 直していないもの: データが無くなった軸(全部非表示、描画先を戻したあと)の範囲が、描き直しの経路で違う
      (1つの軸の描き直しでは前の範囲のまま、全部を描き直すと空の範囲)。見え方だけの差。

## 以前の現在地(2026-10-10): v2.2.0 をリリースした

- **v2.2.0 を公開済み**(タグ `v2.2.0`、PR #122)。PyPI に `graphica-plot` 2.2.0(wheel・sdist)、GitHub Releases に
  `Graphica-2.2.0-setup.exe`・`Graphica-windows.zip`・`Graphica-macos.zip`(3つとも `LICENSE` と `THIRD_PARTY_LICENSES.md` 入りを確認)。
  リリースノートは CHANGELOG の v2.2.0 の節と、インストールの表・macOS 版が未署名の案内・ライセンス(前回と同じ形)。
- Issue #111 に英語で対応内容をコメントして閉じた。
- 次: 利用者からの報告を待つ。確かめていないもの: macOS 実機での軸の上のホイールの拡大量(#108)、
  アプリの中からの更新を実際に使うのは v2.2.0 から次の版へ上げるとき(CI では上書きと起動し直しを確かめている)。
  リリース後の改善候補: 題・軸ラベルの入力で1文字ごとに全体を描き直す(大きなデータでもたつく)。

## 以前の現在地(2026-10-10): 未リリースの修正がそろった

- 2026-10-10 にマージした PR:
  - #116 削除のあと隣を選ぶ・何も選んでいなければプロパティを空にする・選択の通知でボタンを決め直す(下の節)。
  - #117 ファイルダイアログは `gui/dialog_dirs.py` を通す。用途ごとに前回のフォルダ(無ければ「ドキュメント」)、名前を付けて保存は
    保存済みならその場所・未保存ならデータのフォルダ、図・スクリプト・レポートは保存したプロジェクトの隣でプロジェクト名。
  - #118 軸の最小 > 最大を範囲として使い向きを入れ替える(`core/axis_settings.manual_axis_range()` / `axis_inverted()`)。
    ウォーターフォールで X にずらしたら、手動の範囲を手前のトレースの範囲とみなし、ずらした分だけ広げる(ユーザー判断 案 B)。
    Python スクリプトの書き出しで X・Y の反転が抜けていたのも直した。
  - #120 複製が dataset_id まで写していた(ウォーターフォールで同じ段に重なる、保存して開き直すと一覧が複製2つで元が選べない)。
    複製に新しい ID を振り、開くときに同じ ID の系列へ一覧の葉を順に割り当ててから2本目以降に新しい ID を振る。
- 次: v2.2.0 のリリース(未リリースの節: #108 ホイール、#109 エクスポートの単位、#111 対応の #112〜#114、#115 アプリ内の更新、
  #116〜#118・#120)。**リリースはユーザーの指示を待つ。** リリース後に Issue #111 を英語でコメントして閉じる。

## 以前の現在地(2026-10-10): 削除のあとボタンが押せないままになる(PR #116 でマージ済み)

- 削除のあと隣の項目が「今の項目」になるだけで選ばれず、それをクリックしても currentItemChanged が出ないので、選択で決める
  ボタンが無効のままだった。`property_panel.on_dataset_selected` を itemSelectionChanged にもつなぎ、(今の項目, 選択) が
  前回と同じなら飛ばす。総チェックで直した同類: フィット中に選び直すとフィットのボタンが戻る / 選択が無いのに計算後に戻る、
  パレットの「選択した色を削除」と色名の管理の編集・削除・上へ・下へが選択なしでも押せた。軸の設定・レイアウト・各ダイアログの
  条件つきの有効/無効は、戻す経路も含めて問題なかった。
- ユーザー判断(案 A): 削除のあとは隣を選ぶ。何も選んでいなければプロパティを空にする(`shown_dataset()`)。検索で隠れたら決め直す。
- 特性テストの基準: 複数選択を広げたときのプロパティの表示(古い表示が残っていたのが直った)と、通知のつながり・ボタンの初期状態。

## 以前の現在地(2026-10-09): アプリの中からの更新(PR #115 でマージ済み)

- ユーザー判断: 「1 案内を直す + 2 Windows のインストーラー版はアプリの中で更新 + 3 pip の案内」。winget・Homebrew と、
  macOS の自動差し替え(署名していない .app は壊れやすい)は見送り。
- `gui/updater.py`(配布の形・ダウンロードと確かめ・インストーラーの起動)、`UpdateDialog`(リリースノートと形ごとの方法)、
  `core/update_check` にリリースノートと添付ファイル(SHA-256)。閉じる → 起動の順(未保存の確認で取りやめられるように)。
  `installer/graphica.iss` は `/RELAUNCH=1` のときだけ入れ終わったら起動し直す。`package.yml` で上書きと起動し直しを確かめる。
- 添付ファイルの名前(`Graphica-<版>-setup.exe` など)は更新が探すので変えない(RELEASE_CHECKLIST に明記)。
- アプリの中からの更新を実際に試せるのは、この機能が入った版(v2.2.0)から次の版へ更新するとき。

## 以前の現在地(2026-10-09): Issue #111(外部からのフィードバック6項目)に対応した

- 計画と方針は Issue #111 にコメント済み(英語)。ユーザー判断: 5 は「読み込み時に自動配色」、6 は「凡例に表示しない」も付ける、
  2 は前半(表示中の範囲で書き出す)だけ。プレビュー上でドラッグして範囲を選ぶ(2 の後半)は見送り。
- PR #112(マージ済み): 1 対数軸で 0 以下の値を知らせる(`gui/log_axis_notes.py`、draw_event と表示中の軸の切り替えで更新)、
  3「フル解像度」→「データを間引かずに保存/コピー」(解像度とは別)、4 軸の帯以外の余白からの矩形ズーム(近いサブプロットの縁から)。
- PR #113(マージ済み): 2 前半。プレビューのドックとサブプロットごとのバッチエクスポートに「表示中の範囲で書き出す」(既定オン)。
  `canvas.view_overrides` を一時的な図へ深く写す。範囲の記録が変わるたびに `ViewNavigationTool._view_changed()` でプレビューを描き直す。
- PR #114: 5 読み込んだデータセットに今のパレットの次の色(`_style_imported_dataset`、テンプレートの色が優先)、
  6 `Dataset.legend_label` / `hide_from_legend` と `core/dataset.legend_text()`(描画・スクリプトの書き出しで共有)。
- 次: 3 つがそろったら v2.2.0 のリリース(ホイールの拡大量 #108・エクスポートの単位 #109 も含む)。**リリースはユーザーに確認してから。**
  リリース後に Issue #111 を閉じる(閉じる前に、何をどう直したかを英語でコメント)。

## 以前の現在地(2026-10-07): この PC の Python を requirements の版にそろえた

- グローバルの Python 3.13.5 を `requirements.txt` の版にした(matplotlib 3.10.7 → 3.11.2、PySide6 6.9.1 → 6.11.2。ほかは元から同じ)。
  `pip check` に問題なし。編集可能インストールの `graphica-plot`(このチェックアウトの `Graphica_project`)はそのまま。
- これで手元が CI と同じ条件になり、**特性テストの「この PC で既知の5件」(test_exports の png・clipboard、test_rendering の light・dark、
  test_dialog_initial_states[ja])は通る**。基準の作り直しで dialogs_ja のタブバーを元に戻す手当ても要らない。手元のフルスイートは全件成功
  (残るのは test_export_preview_panel の既知の終了時 WARN だけ)。
- 版が違うと特性テストはファイルのバイト列・画素を比べずに飛ばすので、手元で「通った」ように見える。PR #109 はこれで PDF のずれ
  (インチへの換算を逆数の掛け算にして最後のビットが変わった)を見逃し、CI で初めて落ちた。`requirements.txt` を変えたら、この PC もそろえ直す。
- `pip freeze` は日本語のパスの編集可能インストールで落ちる。入っている版の控えは `pip list --format=freeze` で取る。
- 次: 利用者からの報告(特に macOS: 軸の上のホイールの拡大量)を待つ。改善候補: 題・軸ラベルの入力で1文字ごとに全体を描き直す
  (大きなデータでもたつく)。
- **PR のマージの運用(2026-10-09 ユーザーと合意)**: PR を作ったら、CI がすべて通った時点で Claude がそのままマージしてよい
  (マージコミット、GitHub 側のブランチも消す)。CI が落ちたらマージせず、原因を調べて報告する。CI の走らない docs だけの PR は、
  作ったらそのままマージしてよい。GitHub の自動マージや必須チェックは使わない(設定は変えない)。**例外として確認を取るもの**:
  Mac 実機での確認が要る変更、タグ・リリース・PyPI への公開、ほかのセッションの作業とぶつかりそうな PR。

## 以前の現在地(2026-10-06): エクスポートの単位の切り替えで固まる(PR #109 でマージ済み)

- 原因: 単位を切り替えても数字がそのまま新しい単位で読み直され(800 px → 800 cm = 約 47,000 × 35,000 px)、プレビューは書き出しの解像度の
  まま描いてから縮めていた。
- 新しい `gui/export_size.py` に集めた: `ExportSizeFields`(単位を切り替えたら同じ大きさのまま換算、単位ごとの小数の桁、画素数の表示。
  単位のコンボにつなぐほかの処理はこれを作った後につなぐ)、`preview_dpi()`(欄の2倍の画素に合う解像度、下限 20 dpi — それより下は
  FreeType が小さな文字を拒む。下限でも 4000×4000 px を超える図はプレビューを描かず理由を表示)、`confirm_output_size()`(1辺 65,535 px 超は
  止め、1億画素超は確認)。プレビューのドック・エクスポートのダイアログ・その書き出しが使う。`_calculate_size_in_inches` は `size_in_inches()` に委ねる。
- 特性テストの基準(画面の構造: 幅・高さの "800.0" → "800"、画素数の行)と、プレビューのドックの見た目の基準画像を作り直した。
- インチへの換算は割り算にする(`size_in_inches()`。逆数を掛けると最後のビットが変わり、書き出す PDF の中身が基準と違った)。

## 以前の現在地(2026-10-06): 軸のホイールの拡大量とウォーターフォールの「ずらし量をそのまま」(PR #108 でマージ済み)

- **macOS で軸の上のホイールの拡大が大きすぎた**: matplotlib の `scroll_event` の `step` は、Qt が `pixelDelta` を渡すと(トラックパッド・
  Magic Mouse)ピクセル数になる。`view_navigation.wheel_notches()` が Qt の `angleDelta`(どの OS でも来る、1段 = 120)から段の数を出し、
  慣性(`ScrollPhase.ScrollMomentum`)は 0。1回の拡大は `MAX_WHEEL_ZOOM_PER_EVENT`(1.5 倍)まで。速さは環境設定「グラフの操作」
  (`app_settings.WHEEL_ZOOM_SPEED`、slow/normal/fast = 1.1/1.2/1.4、設定の書き出しの末尾)。Mac 実機では未確認 — CI の .app で確かめてもらう。
- **ウォーターフォールのオフセットの指定**: `Dataset.waterfall_offset_mode`('step' 既定 = 従来どおり段の番号 × オフセット / 'absolute' = その系列を
  オフセットだけずらす)。ずらす倍数は `rendering/common.waterfall_offset_steps()` の1か所で、描画・`display_to_data` / `data_to_display`・
  オクルージョンの背景の下端が共有(変換の記録に `'mode'` を追加)。奥行き縮小は段の番号のまま。オフセットの欄は指数表記・±∞。
- 特性テストの基準を作り直した(新しいフィールド、新しい行と環境設定の組、オフセットの欄の表示が "1.0000" → "1")。dialogs_ja のタブバーは元の値に戻した。

## 以前の現在地(2026-10-06): v2.1.0 をリリースした

- **v2.1.0 を公開済み**(タグ `v2.1.0`、PR #105・#106)。PyPI に `graphica-plot` 2.1.0(wheel・sdist)、GitHub Releases に
  `Graphica-2.1.0-setup.exe`・`Graphica-windows.zip`・`Graphica-macos.zip`(どれも `LICENSE` と `THIRD_PARTY_LICENSES.md` 入りを確認)。
  リリースノートは CHANGELOG の v2.1.0 の節と、インストールの表・macOS 版が未署名の案内・ライセンス(v2.0.0 と同じ形)。
- 中身: プロットのマウス操作の作り直し(#95・#101)、Issue #90(#97)、拡大図の直し(#100・#102)、Mac のフォント・色の選択、
  数値の列名、ドックの既定の配置、既定の書式テンプレート(#104)、ネイティブなクラッシュの記録と後回し処理の結び付け(#105)。
- リリース前の直し: ネイティブなクラッシュを `graphica.log` に残す(faulthandler)、後回しの処理(QTimer)をタブに結び付ける。
- 次: 利用者からの報告(特に macOS)を待つ。リリース後の改善候補: 題・軸ラベルの入力で1文字ごとに全体を描き直す(大きなデータでもたつく)、
  この PC の Python 環境を requirements の固定版にそろえる(2026-10-07 にそろえた)。

## 以前の現在地(2026-10-06): Mac のフォント・数値の列名・ドックの既定・既定の書式テンプレート(ブランチ `fix/mac-font-dialog`)

- **Mac でフォントを選んでも反映されない**: macOS の OS のフォントパネルは選択を Qt に通知(changeFont:)で渡し、届かないと
  元のフォントのまま返る。3 か所のフォント選択を `AxisSettingsPanel._ask_font()`(Qt のダイアログ、DontUseNativeDialog)に。Mac 実機では未確認。
- **アプリのログ**(`%LOCALAPPDATA%\Graphica\graphica.log`)から見つけた不具合: Excel の数値の見出し(数値の列名)で、保存できない・
  開けない・データエディタで列名を変えると落ちる。`Dataset` は列名と列を参照する 6 フィールドを文字列にそろえる(`column_key`)。
  修正前に書けてしまったファイルも開ける。ついでに列名の変更と再読み込みが Z 列を追わない件も直した。
- **新しいタブでもプロパティとエクスポートプレビューを並べて出す**: 既定の配置でプレビューをプロパティとタブで並べる。
  Qt 6 ではタブで並べたドックは後ろでも isVisible() が真なので、プレビューは visibleRegion() で見えているときだけ描く。
  `tests/conftest.py` の後片付けが持ち主のいる窓(コンボの選択肢の枠など)まで壊して二重解放で落ちることがあったのを直した。
- **既定の書式テンプレート**: 環境設定 ▸ 新しいプロジェクト。新しいタブの軸と、そのタブで読み込んだデータセットに順に当てる。
- **色の選択もどの OS でも Qt のダイアログに**(`color_history.ask_color`): Mac の OS の色パネルには「最近使った色」の欄が無いため(ユーザー判断)。

## 以前の現在地(2026-10-03): プロットのマウス操作の作り直し・改善候補の残り・Issue #90

- **プロットのマウス操作**(PR #95、マージ済み): 決めた操作体系・作業計画・改善候補リスト(すべて ✅)は
  `docs/dev/PLOT_NAVIGATION.md`。軸の上(目盛りラベルの帯)はホイールで拡大縮小・ドラッグで移動・ダブルクリックでその軸をリセット。
  プロット内はモード無しの左ドラッグで矩形ズーム、右クリックで1つ前の矩形ズームに戻る、ダブルクリックでサブプロットをリセット、
  中ボタンでパン(移動量がずれる不具合を直した)。プロット内のホイールズームは廃止。実装は `gui/tools/view_navigation.py`
  (モードではなく常に有効)。matplotlib のツールバーは廃止し `app.plot_toolbar`(`QToolBar`)にした(UI 構造の基準 `golden/ui/startup_*` を更新)。
- **Issue #90**(PR #97、マージ済み・Issue はクローズ): データセットをまとめて足すとき、描き直しを最後の1回にまとめる
  (`PlotterApp.deferred_redraw()` / `batched_undo_group()`)。列の値で分割(35 グループ)が 4.2 秒 → 0.4 秒、Undo・Redo も同様。
- **公式サイト**(PR #98、マージ・公開済み): 拡大図(インセット)の画像を Graphica の拡大図で描き直した。GitHub リポジトリの
  About の Website は公式サイト(https://stsuruga.github.io/Graphica/)に変えた(Wiki は Wiki タブから)。
- **拡大図の直し**(PR #100、マージ済み): `zoom_y_range` が無ければ自動の Y 範囲を親の軸の Y 範囲に収める
  (収まっていれば今までと同じ)。ダイアログの「Y範囲を指定する」で指定したときだけ保存。`loc1`/`loc2` が無ければ、四角と拡大図を
  どちらも横切らない角を選ぶ((2, 4) が使えればそのまま)。保存済みのプロジェクトにも効く(ユーザー判断)。拡大図を拡大範囲に重ねる
  配置は扱わない(ユーザー判断)。基準は `ui/dialogs_*.json` の InsetDialog と、`rendering/*.pixels.json` の inset を作り直した
  (親の軸は余白なしで自動の範囲を取るので、拡大図の 5% の余白が親の下にはみ出していた)。
- **拡大図の第2 Y 軸・対数・反転**(ブランチ `fix/inset-secondary-y-and-scales`、#100 の上に重ねた PR): 第2 Y 軸のデータセットは
  拡大図の右側の第2 Y 軸に、親の図と同じ高さで描く(ユーザー判断)。親の X・Y・第2 Y の対数と反転を拡大図にも当てる(ユーザー判断)。
  拡大図の右側の軸は `twinx()` ではなく親の子の軸(`ax.inset_axes(..., sharex=...)`)。`twinx()` は Figure に軸を足すので、
  軸だけの描き直し(`cla()`)で消えずに残る。拡大図が反転すると mark_inset の四角の角の番号が見た目と入れ替わるので、線の四角側の角を読み替える。
  特性テストの基準は変わらない。
- **画素の基準はこの PC でも作り直せる**: グローバルの Python は固定版より古いので画素の比較が飛ばされるが、`requirements.txt` の版
  (と Pillow 12.3.0・pytest 9.1.1)を入れた venv を作業フォルダの外に作り、`PYTHONPATH=.` でその python から特性テストや
  `scripts/update_characterization.py -k ...` を回せば、基準と画素まで一致する(master で確認済み)。
- **改善候補リストの残り**(#3・#7〜#10・#12・#13、PR #101):
  モードは凡例の上で押した操作を使わない、ドラッグを軸の外で離したら縁で止めて確定、領域ハイライト・スライス抽出のプレビューを blit に、
  データカーソルは画面上の距離で近い点(棒は頂上、2D マップは Z も)、ステータスバーに選択中のずらした系列のデータ座標、
  固定の目盛り間隔が縮小で溢れない、マウスで変えた範囲を描き直しても保つ(`canvas.view_overrides`)。リストはすべて ✅。
- 次: ユーザーが実機でマウス操作を確かめる。

## 以前の現在地(2026-10-03): フォルダを整理した

- 開発用のフォルダを `D:\ユーザー\shuta\ドキュメント\dev\Graphica\` にまとめ、名前を Graphica にそろえた。
  本体 `Graphica`(旧 `ドキュメント\PlotterApp`)、worktree `Graphica-plugin-track4`(旧 `PlotterApp-plugins`、`feature/plugin-track4`)、
  プラグインのリポジトリ `graphica-plugins\`、git 以前のコード `archive\Graphica_backup`。
- 使い終わった worktree(`PlotterApp-check`・`PlotterApp-refactor`・`PlotterApp-maintenance`)は削除した(ブランチは残した)。
  `docs/plugin-planning-2` にだけあった P-115 のバックログの行は #92 で master に入れた。
- グローバルの Python の editable install は `dev\Graphica\Graphica\Graphica_project` を指す(配布名 graphica-plot。古い graphica 1.4.2 は外した)。
  フォルダを動かしたら入れ直しと `git worktree repair` が要る(CLAUDE.md「Folders on the user's machine」)。
- Claude のサイドバーは、Graphica 関係のセッションを手動グループ「Graphica」にまとめた。

## 以前の現在地(2026-10-03): テストの高速化 A〜H を実装した(PR #91、マージ済み)

- `docs/dev/TEST_SPEEDUP_PLAN.md` の A〜H をすべて入れた(結果と、計画から変えた点は同じファイルの「6. 結果」)。
  - ランナーはテストの前に収集しない。件数は `scripts/count_tests.py` が AST で見積もり、重いファイルは
    `scripts/pytest_slice.py` の `--graphica-slice=k/n` で分ける。`GRAPHICA_TEST_SHARD=i/n` で CI のジョブに分ける。
  - CI: Windows は 3 シャード(lint・mypy は 1 つ目だけ)、macOS は PR などで 2 シャード(master はカバレッジのため 1 つ)。
    ジョブ名は `test-windows (1)` などに変わった。master にはブランチ保護も必須チェックも無い(確認済み、ユーザー了承)。
  - マウスモードの排他は `test_mouse_modes.py` の全42通り(ウィンドウ 7 つ)だけで確かめる。ツールごとのファイルには書かない。
- 手元(16 コア)のテスト一式: 270 秒 → 203 秒。CI の時間は PR のランで前と比べる(前は Windows が約 13.7 分で律速)。
- この PC の Python 環境は PySide6 6.9.1・matplotlib 3.10.7 で、`requirements.txt` の固定版(6.11.2・3.11.2)より古い。
  そのため特性テスト 5 件(画素・画像の大きさ)が落ちる。`core.autocrlf=true` のため `test_packaging` の LICENSE の 1 件も落ちる。
  どちらも変更とは関係なく、変更の前後で同じ 6 件。(2026-10-07 に版をそろえ、特性テストの 5 件は解消)
- **Issue #90**(列の値で分割すると1件ごとに全体を描き直して遅い)は、PR #97 で修正した(マージ済み)。`PlotterApp.deferred_redraw()` / `batched_undo_group()` で描き直しを最後の1回にまとめる(35 グループの分割 4.2 秒 → 0.4 秒)。
- 公式サイトは公開済み(PR #89)。Search Console の所有権の確認と sitemap の送信はユーザーが行う。

## 以前の現在地(2026-10-02): 公式サイトを作った

- **公式サイト** https://stsuruga.github.io/Graphica/ (原本 `docs/site/`、静的な `index.html` 1枚と画像・`sitemap.xml`)。
  紹介・機能一覧・作例・ダウンロード・プラグイン・英語の要約。版とインストーラーのリンクはページの JS が
  GitHub のリリースから埋めるので、リリースでサイトを直す必要はない。プラグインと機能一覧は手で直す。
- 公開は `.github/workflows/pages.yml`。Pages は公開のたびにサイト全体を置き換えるので、サイトとカバレッジを
  ここでまとめて出す(Tests は `coverage-html` を成果物に残すだけになった)。
- 検索: タイトル・説明文・OGP・構造化データ(SoftwareApplication)・`sitemap.xml` を入れた。Google Search Console への
  登録はユーザーが行う(確認用のメタタグ2つを `index.html` の `<head>` に入れた。どちらも消すと所有権の確認が外れる)。

## 以前の現在地(2026-10-02): テストの高速化(フルスイート 約18分 → 約5分)

- **#84**(外部からの PR、グラフ上の左ダブルクリックで表示をリセット)は、使い勝手が悪いというユーザー判断で
  master の履歴から取り除いた(force push。凡例のドラッグなど、ほかの左クリックの操作とダブルクリックが重なる)。
  #85 のデータカーソルの修正(描き直しで Axes ごと消えた注釈を外そうとして止まる、以前からの不具合)は残した。
- **テストの高速化**(このブランチの PR): `scripts/run_tests_chunked.sh` がチャンクを並列に流す(`GRAPHICA_TEST_JOBS`、
  既定は CPU 数)。チャンクはテスト数ではなく重さで切る(ウィンドウを作るファイルと特性テストは 1 件 10、ほかは 1、上限 600)。
  軽いファイルは 1 プロセスにまとめるので、**前のファイルが残した状態に頼るテストは書かない**(`apply_theme` の件を直した)。
  約 20,000 本の棒・3,000 個のラベルを描いていた2件は `small_lttb` で閾値を下げた。4 コアで約5〜6分(42 チャンク)。
- **CI を分けた**: `build.yml`(名前は Tests)= lint・mypy・テスト・install-check・カバレッジ。開発用の文書だけの変更では動かない。
  `package.yml`(Package)= exe・インストーラー・.app。master・タグ・手動と、作り方に関わるファイルを変えた PR だけで動く。
  リリースの成果物は package.yml のランから取る(RELEASE_CHECKLIST.md)。
- この環境(Linux)には日本語フォントが無く、`test_mathtext_preview.py` の1件が落ちる(`fonts-noto-cjk` を入れれば通る)。

## 以前の現在地(2026-09-28): v2.0.0 をリリースした

- **v2.0.0 を公開済み**(タグ `v2.0.0`、PR #74)。GitHub Releases に Windows の zip・インストーラー・macOS の zip、
  PyPI に `graphica-plot` 2.0.0(初めての公開)。PyPI・TestPyPI の Trusted Publisher はユーザーが登録済みなので、
  次からは版を上げてタグを打てば publish.yml が公開まで行う。GitHub Releases は手作業(RELEASE_CHECKLIST.md)。
- 公開後の確認(ユーザー): Releases から落とした exe の起動、可能なら macOS と `pip install graphica-plot`。

### リリースまでの経緯: 再設計(R)の統合後の K をすべて片付けた

**再設計ロードマップ**: https://claude.ai/artifact/6CqRJmWqkgehsr2ekyVUqz
(原本 `docs/dev/refactor_roadmap.html`。進み具合は db の `steps`、改善案は `findings` が正)。
**引き継ぎ**: `docs/dev/REFACTOR_HANDOFF.md`(作業ルール、R-0 の指針、最終の動作確認表)。

- **M0〜M6 完了**、`refactor/architecture` は master に統合済み(#65)。構造は CLAUDE.md のアーキテクチャの節。
- 統合後に残っていた K をすべて片付けた(各 PR をマージ済み): K-39 起動画面(#66)、K-41・K-42 `.pkl` の廃止と拡張子 `.gra`
  (`.graphica` も開ける、#67)、K-3 日本語と `$...$` の混在(#68)、K-26 テストが非公開メソッドを呼ぶ件は窓口を残す方針を
  CLAUDE.md に(#69)、K-10 英語表示の範囲(#70)、K-38 関連付け・インストーラー・二重起動の防止(#71、CI の成果物
  `Graphica-windows-installer`)、K-45 第 2 Y 軸の範囲・対数・反転・目盛り(#72)、K-16 PySide6 6.11・matplotlib 3.11(#73)。
- K-16 の要点: matplotlib 3.11 では `axes.prop_cycle` の色が RGB の組で返る。色を文字列で扱う側は
  `core/color_palettes.py` の `default_color_cycle()` を使う(QColor に組を渡すと PySide6 6.11 はプロセスごと落ちる)。
  PySide6 6.11 からは closeEvent・eventFilter の中の例外が表に出る。特性テストの基準は新しい版で作り直した(ENVIRONMENT.md)。
- 特性テストの数値は、基準を作った機械(`golden/MACHINE.json`、この PC)ではビット単位、CI などでは許容差で比べる(#32)。
  画素は `recorder.PIXEL_ENVIRONMENT` の版と一致するときだけ比べる。版を上げたら基準の作り直しを忘れない(一致しないと黙って飛ばす)。
- 実行時の注意: 作業フォルダ外から Python を動かすと、メインの PlotterApp(editable install)の graphica を読む。`PYTHONPATH=.` を付ける。
  既存ファイルは CRLF なので、複数行の置換は改行をそろえてから行う。CI の結果は `gh pr checks` で見る(`jq` は無いので `--jq` を使う)。
  ruff はアプリだけでなくテストにも掛ける(`ruff check .`)。コードを別モジュールへ移したら、`pyproject.toml` の packages と
  `tests/test_broad_except_allowlist.py` の数も合わせる。テストの差し替えは、移したコードが名前を引くモジュールに向ける。
  PR のブランチは `gh pr view N --json state` が MERGED になってから消す。

## 以前の現在地(2026-09-19、保守性ボード F〜J)

**保守性ボードを公開(2026-09-18)**: https://claude.ai/artifact/SQ8zoWEC7SBnxEJNL7GDtU
(ソース `docs/dev/maintenance_board.html`、db の `status` コレクションが状態の正)。
F 安全網 / G プラグイン窓口 / H 分割 / I pip 配布 / J コメント整理 の17項目。項目IDで指示が来る。
**ユーザー指示: どの項目でも、触ったファイルについて pip 配布に向けた整理とコメントの最小化を一緒に行う**
(詳細はボードの「作業ルールと引き継ぎ」)。

**保守性ボードの進捗(ブランチ `refactor/maintainability`)**
- F-1 完了: ruff を導入(`pyproject.toml` の `[tool.ruff]`、ルールは `F`・`E9`・`B`(B905 以外)・`PLE`、
  `ruff==0.16.8` を requirements.txt と dev extras で固定)。既存の違反 62 件を解消。CI の Windows ジョブで
  テスト前に `ruff check .`、`pull_request`(master 向け)トリガーを追加。
  **コメント整理の範囲**: J-1 の方針が決まるまでは、触ったファイルのうち設定ファイルは全体、
  コードは変更箇所の周辺だけ整理する(大きいファイル全体の整理は J-1/J-2 で)。
- F-2 完了(`0828189`): `except Exception` 72か所を仕分け。利用者に表示するだけだった17か所にも traceback を
  ログに残す、黙って握りつぶしていた箇所は例外の種類を絞るかログを残す。
  `tests/test_broad_except_allowlist.py` がファイルごとの数を固定している(増やすときは理由を書いて表を更新)。
- K(ついでの改善、ボード db の `findings`): K-1, K-2, K-4, K-11, K-12, K-13 を修正済み(各 `fix:` コミット)。
  K-3, K-5〜K-10 は M 以上なので、着手前に直し方の選択肢を示して確認する。
- F と J-1 は PR #14 で master に取り込み済み(2026-09-19、マージコミット 5c5fd4e)。J-1 のコメント方針は
  CONTRIBUTING.md「コメントと docstring」、見本は core/named_colors.py。
- G-1〜G-3 完了、PR #15 で master に取り込み済み(マージコミット 97f2c74)。プラグイン API 2.0: プラグインは
  PluginContext(タブ×プラグインごと)で本体を操作し、import してよいのは graphica.plugin / graphica.plugin.testing
  だけ。版は「主番号一致・小番号以下」で読み込む。tests/test_plugin_public_api.py が公開 API を固定。
  ハブを再公開(Version 4)、P-805 は 2.0 対応を push 済み(graphica-plugin-element-constants main 6b7b4ca)。
- I-1 完了、PR #16 で master に取り込み済み(マージコミット 00fa917、2026-09-19)。本体は Graphica_project/graphica/ の
  1パッケージ。旧名の別名は残さない。旧形式 .pkl の "core.dataset" だけ読み替える。起動は python -m graphica
  (main.py は薄い入口)。master のコード変更の停止は解除してよい。
- K-14(pip 版で site-packages に plugins フォルダを作ろうとする)を c085c43 で修正。
- H-1 完了、PR #17 で master に取り込み済み(マージコミット a5e8b61、2026-09-19): DatasetMixin(4,222行)を graphica/gui/datasets/ の機能クラスに分けた。
  タブが self.peaks / fitting / processing / colors / transfer / overlays / plugin_runs / property_panel を持ち、
  プロパティ欄以外は DatasetHost(host.py)だけを通して本体に触る。右クリック/メニューバーのデータセット
  メニューは actions_menu.py。DatasetMixin に残したのはツリーの管理(追加・削除・複製・フォルダ・表示/非表示・
  並べ替え)と、プロパティ変更後の再描画だけ(約400行)。途中で見つけた「機能クラスが自分をダイアログの親に
  渡して TypeError」の取りこぼし 19 か所は fix コミット2件で修正(このブランチ内の退行で master には無い)。
  tests/test_dataset_controllers.py が再発を静的に防ぐ。CLAUDE.md に gui/datasets/ の説明を追加。
- H-5 完了、PR #18 で master に取り込み済み(マージコミット 5c4e249): 軸の設定(約80キー)の既定値を graphica/core/axis_settings.py の
  AXIS_SETTING_DEFAULTS に集め、読むのは axis_setting(settings, key) だけ(画面・描画・スクリプト書き出しの
  181か所)。古い共通キー ticks_visible 等の読み替えもここ。挙動と保存形式は不変。tests/test_axis_settings.py。
- H-2 完了、PR #18 で master に取り込み済み(同上): canvas の _draw_data(517行)を軸ごとの処理と _draw_1d_dataset の段階
  (ずらし・欠損値・間引き・平滑化/種類ごとの描画・背景・誤差・帯・ラベル)に、_apply_appearance(348行)を
  _apply_* の並びに分けた。組み込みの plot_type は gui/plot_type_drawers.py の表(プラグインの種類と同じ引き方)。
  632通りの描画(全種類×各オプション×ライト/ダーク×解像度)で画素と描画後の状態が分割前と一致することを確認。
  canvas.py のコメントも整理(2,309行→1,597行)。
- H-3 完了、PR #19 で master に取り込み済み(マージコミット 33aadc5): PlotterApp.__init__(1,667行)を、呼ぶ順番どおりの18個の組み立てメソッド
  (_load_designer_ui … _connect_and_initialize)の呼び出しだけにした。formLayout_3 への番号指定の insertRow
  7か所は _insert_form_row_after(form, 基準のウィジェット, …) に置き換え。組み立て結果(ウィジェット789個の木・
  位置・文字・表示・シグナル接続数、メニュー、ツールバー、属性)が分割前と一致することを確認。コメント 554→130行。
- H-4 完了、PR #20 で master に取り込み済み(マージコミット 12240bd): メニューバー(_create_menu_bar 414行)を graphica/gui/menu_bar.py の一覧表
  (Item / Submenu / DockToggle / 区切り線、呼び先は PlotterApp のメソッド名)と組み立て関数 build_menu_bar に
  置き換え。作った QMenu・menuAction・QAction はすべて app._menu_keepalive が持つ(PySide6 の回収対策を1か所に)。
  _connect_signals はサブプロット・軸の設定・データセットの3つに分割(つなぐ順は同じ)。組み立て結果が変更前と一致。
- H はすべて完了・取り込み済み。
- I-2 完了、PR #21 で master に取り込み済み(マージコミット ea77f57): 起動コマンドを gui-scripts に(コンソールを開かない)。依存は範囲指定
  (PySide6<6.10・matplotlib<3.11 はフルスイートで確かめた minor 版まで、numpy/scipy/pandas は次のメジャーの手前、
  pandas<3)。exe と CI のテストは requirements.txt の固定版のまま。LICENSE と THIRD_PARTY_LICENSES.md を wheel に
  同梱(README と同じくリポジトリ直下の複製、tests/test_packaging.py が一致を確かめる)。CI に install-check
  (Windows、Python 3.10/3.13 のまっさらな環境に wheel を入れて scripts/check_installed_app.py で起動)。README に
  pip での入れ方。途中で K-15(Tabler Icons の MIT 表示が無い)を修正、K-16(matplotlib 3.11 と PySide6 6.11 で
  動かない)を登録。
- I-3 完了、PR #22 で master に取り込み済み(マージコミット 945b7ef): 配布名は graphica-plot(ユーザー決定。PyPI の graphica は別人のもの。import 名と
  起動コマンドは graphica のまま)。v* タグの push で .github/workflows/publish.yml が TestPyPI に上げ、そこから
  graphica-plot だけを取って起動を確かめてから本番 PyPI に上げる(Trusted Publishing、トークン不要)。
  **まだ一度も公開していない**: PyPI/TestPyPI のアカウント作成と pending publisher の登録、GitHub の環境
  testpypi/pypi の作成はユーザーの操作(docs/dev/RELEASE_CHECKLIST.md「PyPI 公開の初回準備」)。
  既存タグ v1.4.2 には publish.yml が無いので、初回の公開は次の版のタグから。
- I はすべて完了・取り込み済み(PyPI への初回公開はユーザーの初回準備の後、次の版のタグで)。
- J-2 完了、PR #23 で master に取り込み済み(マージコミット b1b6b3f): H で触らなかったファイルを中心に約70ファイルのコメントと docstring を
  J-1 の方針で整理(graphica/ 全体の説明行 8,058 → 2,574)。各コミットで scripts/check_comment_only_diff.py が SAME。
  theme.py の QSS 内コメントは、build_qss() の出力がコメントを除いて一致することで確認。プラグイン向けの公開 API
  (plugin_api / plugin_context / plugin_testing / plugin_types)は Args/Returns を残す方針なので対象外。
  画面や生成物に出る文字列の中の項目番号(3か所)は表示の変更になるので K-17 として登録。
- J-3 完了、PR #23 で master に取り込み済み(同上): 呼び出し元の無いコードを削除。AppContext(gui/app_context.py、ユーザー決定で丸ごと。
  PluginContext が役目を引き継いだ)、settings_mixin の未接続スロット2つ、テストからしか呼ばれない
  get_multi_peak_param_names と plugin_api の get_registered_* 5つ、未使用の定数4つ。simulate_hex_color は
  プラグインハブの計画が名前を出しているので残した。
- J-4 完了、PR #23 で master に取り込み済み(同上): graphica/core と graphica/plugin の全関数(約280)に型注釈。mypy==2.3.1 を
  [tool.mypy](disallow_untyped_defs、pandas/scipy は Any)で設定し、CI の Windows ジョブで ruff の後に実行。
  Dataset の None 既定のフィールドは Optional に、プラグインの記録の callback 類は object から Callable に。
  配列の引数はリスト・Series・ndarray が来るので Any。gui/ は対象外(少しずつ広げる、CLAUDE.md に記載)。
- J はすべて完了・取り込み済み。
- F-3 完了、PR #24 で master に取り込み済み(マージコミット e13067c): scripts/run_coverage.sh の最後に coverage report --fail-under を追加。下限は 92%
  (環境変数 COVERAGE_MIN で変えられる)。このブランチの実測は 93.8% で、docs/COVERAGE.md と COVERAGE_DETAILS.md も
  その計測で更新。CI は master の push でだけ計測するので、そこで下がると build-macos が失敗し Pages への公開も止まる。
- ボードの F〜J はすべて完了・master に取り込み済み。残りは K の未着手分(K-3, K-5〜K-10, K-16, K-17)だけで、
  いずれも着手前に直し方の確認が要る。
- 堅牢性を上げる追加の大規模案(変更経路の一本化、Undo の全面化、保存形式の検査、描画の画像比較の常設化、
  gui/ への型検査、失敗の戻り値化)を提示したが、ユーザー判断でボードには載せない(2026-09-20)。

**保守性ボードの作業場所と進め方(2026-09-18 決定)**
- 作業は別チャットで、ブランチ `refactor/maintainability` を使う。フォルダは worktree
  `D:\ユーザー\shuta\ドキュメント\PlotterApp-maintenance`(本体フォルダ PlotterApp は master のまま)。
- 理由: プラグインのリポジトリは本体フォルダ `PlotterApp/Graphica_project` を editable install で
  参照している。そこで I-1(`graphica.*` への再編)などをすると、進行中のプラグイン開発が壊れる。
  **worktree 側で `pip install -e` しないこと**(プラグインの参照先が worktree に移ってしまう)。
  worktree ではアプリもテストも `Graphica_project/` から直接実行する。
- CI は master と tag の push でしか動かない。ブランチの検証はローカルのフルスイート
  (`bash scripts/run_tests_chunked.sh`)で行い、F-1 で `pull_request` トリガーを追加して
  PR でも CI が回るようにする。
- master への取り込みは区切りごとに PR で行う(目安: F 完了 / G 完了 / I-1 単独 / H は1項目ずつ /
  J は適宜)。取り込み前にフルスイートと PR の CI を緑にする。長期間ためない。
- master 側でも、プラグインのチャットによる `PLUGIN_DEVELOPMENT_PROGRESS.md` の追記や、
  緊急の不具合修正はありうる。ブランチには定期的に master を取り込む。
  I-1(全ファイルの import 書き換え)の期間だけは、master のコード変更を止めてもらう(ユーザーに連絡)。
- リリースはブランチからは行わない。master に取り込んでから通常の手順(RELEASE_CHECKLIST.md)で。
- **ついでに見つかったアプリの改善も同じブランチで直す**(ユーザー指示)。ボードの「K」
  (db の `findings` コレクション、doc_id `K-n`)に登録してから直す。ユーザーもボードのフォームから追加できる。
  挙動を変える修正はリファクタリングのコミットに混ぜず、1件1コミット(`fix:`)でテストを先に書く。
  仕様判断が要るもの・M 以上は確認してから。詳しいルールはボードの「作業ルールと引き継ぎ」。

### 以前の状況(2026-09-17)

**プラグイン開発ハブを公開(2026-09-17)**: https://claude.ai/artifact/GZ3LTLJjbxj1LQsAhZFg2o
(ソース `docs/dev/plugin_hub.html`、db capability)。プラグインは1件ずつ別チャット・別リポジトリで
開発し、状態はハブの db(collection `plugins`)が正。各項目に引継ぎプロンプトあり。
2026-09-28 から新しい案は「計画チャット」で方針だけ決めてハブに追加する(状態「方針のみ」、
詳細は開発チャットで詰める)。最初の追加は P-316(質量分析パック)。
着手順 1 は P-402(統計検定)。詳細は `docs/dev/PLUGIN_DEVELOPMENT_PROGRESS.md` の「次にやること」。

**公開に向けた整備(v1.4.2 公開後、同日)**: リポジトリの About(説明文・Wiki へのリンク・トピック10件)を設定。
README 冒頭に日英の概要・バッジ・スクリーンショット(`docs/images/main_window.png`)・入口リンクを追加。
Issue フォーム(不具合/要望、白紙 Issue は無効、Wiki へのリンク)、PR テンプレート、`CONTRIBUTING.md` を追加。
**計画・引き継ぎ資料を `docs/dev/` へ移動**(このファイルも含む)。`docs/` 直下は利用者/貢献者向けの
`plugin_development.md` と自動生成の `COVERAGE*.md`、`images/` だけにする方針。

**v1.4.2(不具合修正11件)をリリース済み**: https://github.com/STsuruga/Graphica/releases/tag/v1.4.2 (master CI・タグCIとも両OS成功、成果物で exe 内バージョン 1.4.2 と xlrd 同梱を Windows/macOS とも確認)。Wiki も修正に合わせて更新済み(12ページ、公開ページでリンク切れ0・画像59/59を確認)。ユーザーが2026-09-17 00:34に指示し、5時間後に予約実行した。
方針確認で決まったこと: `.xls` は xlrd を依存に追加 / 完了条件はリリースまで / Wiki も修正に合わせて更新。

| 項目 | 対応 |
|---|---|
| Ctrl+Shift+S 重複 | 名前を付けて保存だけに。エクスポートはショートカットなし。全アクションのショートカット一意性をテスト |
| 保存確認 | `ProjectModel.content_fingerprint()`(保存内容のハッシュ、active_axis_index除外)で判定。タブを閉じる/終了/プロジェクトを開く(メニュー・最近使ったファイル)で「保存/保存しない/キャンセル」。**テストは conftest の `GRAPHICA_CONFIRM_UNSAVED_CHANGES=0` で無効化**(モーダルでハングするため) |
| .txt/.xls | `gui/workers.py` の `BUILTIN_DATA_FILE_EXTENSIONS` に一本化、xlrd 追加。区切り文字をワーカー側でも推測(タブ区切りCSVが2列チェックで弾かれていたバグも修正)。`tests/fixtures/legacy_two_sheets.xls` |
| データ点ラベル上限 | 実測 約2.5ms/件・再描画ごと(1,000件2.5秒、20,000件68秒)→ 安定性を担保できないので確認ダイアログ廃止・非表示のまま理由をパネルに表示 |
| フィット曲線 solid 表示 | `core.dataset.linestyle_name` で '--'/'dashed' を正規化(リストのアイコンも同じ不具合だった) |
| 標準偏差 | `core.analysis.sample_standard_deviation`(ddof=1)に統一。要約の「σ」→「SD」。Z-score も n−1 |
| 凡例ドラッグ | **そもそもドラッグ不能だった**(matplotlib 3.x に無い `draggable()` を握りつぶし)。`set_draggable(update='loc')` + `legend_position` 保存 |
| パレット管理 | 組み込みパレットも初期選択対象に |
| ミニマップ | 有用性判断: ピーク位置の点はズーム先の目安として有用、かつ散布図全般が線で結ばれる不具合だったため、点系の種別を点で描く修正にした(除外はしない) |
| プレビューPDF | `gui/export_settings.export_rc_params` に全経路を一本化 |
| README/CLAUDE.md | 現行UIに合わせて全面更新、Wiki へのリンク。環境設定のオートセーブ既定保存先表示も修正 |

リリース前のカバレッジ付きフルスイート: 109チャンク・3,074 passed・失敗0(既知の test_export_preview_panel WARN のみ)。
| 行カバレッジ | **93.4%** (14,302 / 15,109 行) |
| 分岐カバレッジ | 88.6% (3,499 / 3,948) |

### 以前の状況(2026-09-16)

**v1.4.1(目盛線の長さ設定)をリリース**: 目盛線の長さ設定。
`major_tick_length`(pt、既定3.5)/`minor_tick_length`(pt、負値=自動=主×2/3.5)。
軸サイズに対する倍率ではなく pt の絶対値にしたのはユーザー判断(文字・線も pt 固定で、
目盛りだけ相対にすると大サイズ出力で比率が崩れ、多パネル図で長さが揃わない)。
「大サイズ出力で全体が小さくなる」対策のエクスポート一括スケーリングは検討したが
今回は不要とされた。テスト: `tests/test_tick_length.py`。
リリース前にカバレッジ付きフルスイート: 101チャンク・2,938 passed・失敗0(既知WARNのみ)、
行93.4%/分岐88.6%。カバレッジの詳細(全モジュールの数字と未到達の行番号)を
`docs/COVERAGE_DETAILS.md` として新たにコミットするようにした。
**公開済み**: https://github.com/STsuruga/Graphica/releases/tag/v1.4.1 (master CI・タグCIとも両OS成功)。
今回から macOS の zip は1段(`Graphica.app` + ライセンス2ファイル)になったことを成果物で確認済み。

**カバレッジレポートを GitHub Pages で公開**(ユーザー判断: バッジ・Actionsサマリー・Codecov は不要、Pages のみ)。
CI の macOS ジョブが `scripts/run_coverage.sh` でテストを実行し、master の push のときだけ
`deploy-coverage` ジョブが htmlcov を https://stsuruga.github.io/Graphica/coverage/ に出す。
リポジトリ設定の Pages ソースは「GitHub Actions」(API で設定済み)。タグの push や
テスト失敗のランでは更新されない。公開レポートは macOS 計測なので Windows 専用分岐は未到達扱い。
計測で macOS ジョブが約11分→約19.5分に伸びたため、**計測は master のランだけ**にし、
タグ(リリース)のランは計測なしのチャンク実行に戻した(ユーザー判断)。

**改善ボードは D-3(統計検定プラグイン、ユーザー判断で保留)を除き全20項目完了。
v1.4.0 のリリース準備まで済んでいる。**

- バージョンは `core/version.py` で **1.4.0**。`CHANGELOG.md` に v1.4.0 の節を記載済み
  (v1.3.5 以降、改善ボード全項目が未リリースだったため一括で書いた)。
- **リリース前の総点検を実施し、バグは検出されなかった**:
  compileall / 全71モジュールのimport / pyflakes(未定義名ゼロ) /
  47ダイアログの実構築 / dialogs分割の同一性検証(45クラスが1文字も変わらず移動) /
  フルスイート2,920 passed・0失敗 / カバレッジ93.4% /
  PyInstallerビルド成功(分割後モジュールがPYZ内に含まれることを確認) /
  exe起動25秒・ログに新規エラーなし。
  直したのは今回入れた未使用import 4件のみ。
- **`LICENSE`(MIT)と `THIRD_PARTY_LICENSES.md` を新設**。同梱している
  Qt/PySide6 が **LGPL v3** であることと再配布時の条件を明記した。CIが
  Windows/macOS 両方の成果物にこの2ファイルを同梱するようにしてある
  (exeだけ配ると条件を満たせない)。
- **カバレッジ計測の仕組みを追加**。`bash scripts/run_coverage.sh` で
  `docs/COVERAGE.md` と `htmlcov/` を生成する。チャンクごとに別プロセスなので
  `parallel = true` + `coverage combine`。実行方法を二重に持たないよう、
  チャンク実行は `run_tests_chunked.sh` に一本化し `GRAPHICA_COVERAGE=1` で
  切り替える。
- **`docs/dev/RELEASE_CHECKLIST.md` を新設**。過去にハマった点(CIのwebhook遅延、
  exe化でしか出ない ModuleNotFoundError、macOSの.app破損、Gatekeeper)を
  手順に織り込んである。**リリース作業はこのファイルの順に進めること。**

- **★ macOS の CI が2回連続で落ちていたのを発見・修正した**(Windowsジョブは通って
  いたため手元では見えなかった)。原因は C-1 の実機フィードバック対応で
  **見出しの文字サイズを px で固定した**こと。このアプリはQSSでフォントサイズを
  指定しておらず、フォームのラベルはOS既定で描かれる — その既定が
  **Windows 9pt / macOS 13pt前後**と差が大きいため、13px固定の見出しは macOS では
  「見出し13px < 項目15px」と逆転し、ユーザーがWindowsで指摘したのと同じ症状に
  なっていた。`theme.heading_point_sizes()` を新設し、**アプリ既定フォントからの
  相対(本文+1pt / +2pt)**で決めるよう変更。テスト側も「QSSに書いた数値」と
  「QFontMetrics の実寸」を突き合わせる誤った比較をやめ、**実際に描かれる高さ同士**
  を比べるようにした。`em` 単位も試したが Qt のQSSでは効かなかった。

**v1.4.0 は公開済み**: https://github.com/STsuruga/Graphica/releases/tag/v1.4.0
(Windows 121MB / macOS 85MB、どちらも `LICENSE` と `THIRD_PARTY_LICENSES.md` 同梱)。
タグのCIは Windows 20分28秒・macOS 11分33秒でどちらも成功。

- **★ macOSの成果物が二重zipになっていた**(`Graphica-macos.zip` を展開すると
  中に `Graphica-app.zip` がある)。ライセンス同梱のために `.app` を単体で
  ditto してから zip で包み直したのが原因。**CIは修正済み**(ステージング
  ディレクトリに `.app` とライセンスを並べてから ditto するので、次回から
  1段で展開できる)。v1.4.0 のリリースノートには二重zipである旨を明記した。
- **次に実機で確認すべきこと**: Windows/macOS 両方でダウンロードして起動できるか。
  特に macOS は未署名なので、右クリック ▸ 「開く」での起動を確認する。

---

## 次にやること(2026-09-08時点、TODO)

- **2026-09-08、コードベース全体の監査を実施し、改善項目20件を「Graphica 改善ボード」
  (Artifact: https://claude.ai/code/artifact/947b83ab-3d04-406f-91ca-824ac03d5513 )に
  まとめた**。カテゴリはA:バグ(6件)/B:アーキテクチャ(4件)/C:GUI導線(4件)/
  D:新機能提案(3件)/E:性能(3件)。各項目に根拠(ファイル:行)と対応方針を記載しており、
  **項目IDで指示すればそのまま作業指示として使える**(例:「改善ボードのA-1をやって」)。
  進捗はArtifactのdb機能に保存されるため、別セッションからも
  `read_db`(collection `status`、doc idが項目ID、body `{state: todo|doing|done}`)で
  確認できる。**未着手の重要項目**:
  **完了済み(2026-09-08)**:
  - **C-1(データセットのプロパティパネルのサブセクション化)**:
    `formLayout_4`(Designer生成分+実行時追加の**39行が1本**)を、
    `DATASET_PROPERTY_SECTIONS`(`gui/main_window.py`)で定義した**7つの
    折りたたみ可能なサブセクション**に分割した。
    - **着手前に実測した根拠**: 表示行数はプロット種別によって
      1D Scatter 20行(パネル高763px)〜2Dグリッド 30行(1134px)まで動き、
      **トグルひとつで最大371px伸縮**していた。ボードの「41行」は当時の値で、
      A-5以降の実測は39行。
    - **区分(ユーザー決定、案Aを採用)**: データ列(5)/基本スタイル(10)/
      グラデーション(3)/ウォーターフォール(6)/2Dマップ・値による配色(9)/
      表示の追加要素(3)/配置・情報(3)。ボード原案の7区分は
      **凡例名・平滑化2行・データ点ラベル2行・フィット情報の計6行がどこにも
      入らない**ことが精査で判明したため、そこを埋めた案に差し替えた
      (GUIモックアップを提示して選んでもらった)。
    - **折りたたみの既定(ユーザー決定)**: **全展開 + 開閉状態をQSettingsに記憶**。
      保存するのは「**閉じている**セクションのキーのJSON配列」なので、
      キーが無い/空=全展開。新しいセクションを足しても移行処理が要らない。
    - **番号指定の insertRow(N, ...) はこのパネルから完全に消えた**。従来は
      行1〜5の挿入が「この順に実行されること」に依存する地雷だった
      (CLAUDE.mdが警告していた当該箇所)。以降の追加は
      `self._prop_form(<キー>).addRow(...)` で末尾に積むだけでよい。
    - **中身が全部隠れたセクションは見出しごと隠す**
      (`_update_property_section_visibility()`)。でないと折りたたみで
      減らしたぶんを見出しが食い返す。C-2の「選択状態で空になるサブメニューは
      出さない」と同じ方針。`dataset_mixin.py`の4つの
      `_update_*_controls_visibility()`の末尾(ウォーターフォールの早期return
      分岐も含む)から呼ぶ。
    - **移設は `takeRow()` で行う(`removeRow()` はウィジェットごと破棄するので
      使ってはいけない)**。Designer生成の「平滑化」チェックボックスだけは、
      後から追加される「平滑化の手法」と隣接させるため意図的に移設を保留し、
      手法コンボの直前で足している(そのまま移すと間に「透明度」が挟まる)。
      「フィット情報」も同様に、非表示100pxの欄が先頭に来ないよう
      セクション末尾へ回した。
    - **併せて D-2 でフラグしたまま残っていた潜在問題を解消**:
      プラグインが `register_plot_type()` で登録する名前は任意長のため、
      長い名前でプロパティドックが横にはみ出す恐れがあった。
      `plot_type_combo` に `AdjustToMinimumContentsLengthWithIcon` +
      `setMinimumContentsLength(16)` を設定して根本対処した
      (ベースライン画像の取り直しがC-1と共通なので同じ回にまとめた、
      ユーザー承認済み)。
    - **ベースライン画像2枚(`main_window_light.png`/`main_window_dark.png`)を
      取り直した**。見出し7本ぶんパネルが約133px縦に伸びるため
      (全展開時)、意図した見た目の変更。
    - サブセクションの見出しは `objectName="property_subsection_toggle"`
      (トップレベルの2つは従来どおり `collapsible_section_toggle`)。
      分けておくことで theme.py で一段控えめにスタイルでき、
      「トグルボタンはちょうど2つ」を前提にした既存テストも壊れない。
    - **★ 実機フィードバックで3件追加修正(いずれも同日)**:
      1. **「データ追加するまで(セクションを)動かせない」**。Designer が
         `properties_groupbox` 自体を `setEnabled(False)` にしており、**Qtは
         無効な親の下の子を個別に有効化できない**ため、中に入れた見出しまで
         道連れで押せなくなっていた。開閉は「選択中のデータセットを編集する
         操作」ではなく「パネルの見せ方を変える操作」なので、グループボックスは
         常に有効にし、無効化は各セクションの**中身(body)だけ**に掛ける
         (`_set_dataset_property_fields_enabled()`)。
         `tests/test_dataset_mixin.py`の
         `properties_groupbox.isEnabled() is False` を見ていたアサーションも
         body側を見るよう更新した。
      2. **見出し直下に33pxの死んだ隙間**。24pxは`theme.py`の
         `QDockWidget QGroupBox`が「自身のタイトルを置く場所」として確保する
         `margin-top:18px + padding-top:6px`だが、`_wrap_in_collapsible_section`は
         タイトルを空にして見出しを外のトグルボタンへ出しているので丸ごと無駄。
         `collapsibleBody`プロパティを立てて`QGroupBox[collapsibleBody="true"]`で
         0にした(トップレベル2セクションの両方に効く)。残り9pxは
         `gridLayout_4`の既定余白で、これも0に。
      3. **見出しと項目の区別がつきにくい**。当初は「外側のアコーディオンより
         控えめに」という意図で11.5px・細字・薄い色にしていたが、**このアプリは
         フォントサイズをQSSで指定しておらず、フォームのラベルはOS既定
         (約12〜13px)で描かれる**ため、見出しのほうが本文より小さく薄いという
         階層の逆転になっていた。案を3つ提示して**案1(罫線+太字)を採用**:
         見出しは12px/`font-weight:600`/`text_primary`/左端、区切りは上に
         0.5pxの罫線(1本目だけは親見出しと二重線に見えるので引かない)、
         項目側は12px字下げ。**`QToolButton`の既定は「文字幅ぴったり」**なので
         `setSizePolicy(Expanding, Fixed)`を入れないと罫線が文字の下までしか
         引かれない点に注意。
      4. **インデントが逆転**。実測すると親の見出しは`padding-left:4px`、子は`0`で、
         **子のほうが4px左**に出ていた。親(4px)→子(12px)→中身(24px)の
         階段にした。**`QToolButton`の既定は「文字幅ぴったり」**なので
         `setSizePolicy(Expanding, Fixed)`が無いと罫線が文字の下までしか
         引かれない(これも実地で踏んだ)。
      5. **見出しが中の項目より小さい**。`QFontMetrics`で実測したところ、
         子見出し12px・**項目ラベルも実高さ12px**(9pt)で、太さしか違わなかった。
         親14px > 子13px > 項目12px の階段にした。
      6. **ホバー時の文字色が白で消えていた**(私の実装ミス)。`accent_text`は
         ライトモードで`#FFFFFF`(アクセント**背景に載せる**文字色)なので、
         薄い背景のホバーに使うと見えなくなる。`selection_accent`へ。
    - テスト: `tests/test_property_sections.py` を新設(57件)。

- **B-2(`gui/dialogs.py` の分割)、2026-09-15完了**:
  5,560行・47ダイアログの1ファイルを、機能群ごとの**6モジュール**へ分割し
  `gui/dialogs/` パッケージにした。粒度はユーザー決定(1ダイアログ1ファイルの
  47分割ではなく、機能群でまとめる案を採用)。
  | モジュール | 行数 | 担当 |
  |---|---|---|
  | `data_import` | 719 | 取り込み・列の型・新規データセット |
  | `data_edit` | 715 | 列の計算/文字列操作・行フィルタ・重複X |
  | `analysis` | 1,690 | フィット・ピーク・ベースライン・積分・規格化・外れ値 |
  | `export` | 528 | 画像/一括エクスポート・キャプション・色覚シミュレーション |
  | `appearance` | 1,036 | ラベル書式・配色パレット・登録色・凡例順・矢印・インセット |
  | `app` | 1,160 | 環境設定・ヘルプ・ようこそ・コマンドパレット・プラグイン引数 |
  - **呼び出し側44箇所は1行も変えていない**。すべて
    `from gui.dialogs import X` の形だったので、`__init__.py` の再エクスポートで
    吸収できた。
  - **着手前の調査で分割の安全性を確認済み**: クラス間参照は4箇所だけ
    (`ColumnPreview→ColumnType`、`MultiPeakFit→PeakSettings`、登録色の2つ→
    `_named_color_icon`)で、いずれも同じモジュールに収めたので**循環importは無い**。
    モジュールレベルの定義も`logger`と`_named_color_icon`のみだった。
  - **★ 分割で1件だけ壊れた**: `tests/test_dialogs.py` が
    `monkeypatch.setattr("gui.dialogs.QDesktopServices.openUrl", ...)` と、
    **ダイアログが取り込んだ名前をフラットなモジュール上で差し替えて**いた。
    パッケージ化後は `gui.dialogs.app` が持ち主なので、そちらを指すよう修正。
    パッケージ側はクラスを再エクスポートするだけなので、そこを差し替えても
    ダイアログからは見えない。
  - **`pyproject.toml` の packages に `gui.dialogs` を追加**。ここは明示列挙
    なので、足し忘れると `pip install -e Graphica_project` した外部プラグイン
    リポジトリから見えなくなる。
  - テスト: `tests/test_dialogs_package.py` を新設(16件)。**再エクスポートの
    網羅性**(足し忘れは遅延importのせいで「その画面を開いた瞬間」まで分からない)、
    **サブモジュール間importの禁止**、**1モジュールが再肥大化しないこと**、
    **呼び出し側がサブモジュールを直接参照し始めていないこと**を固定している。
  - フルスイート100チャンク・2,920 passed・0失敗(既知のWARNのみ)、17分10秒。

- **E-3(テストスイートの実行時間)、2026-09-15完了。約35分 → 約17.5分**:
  `pytest --durations` で上位を潰す作業のつもりで着手したが、**根本原因は
  個々のテストではなくスイート全体の衛生状態**だった。
  - **★ 根本原因: テストが閉じずに残したウィンドウが溜まり、後ろのテストほど
    遅くなっていた**。`test_main_window.py` の165件を通す間に**生存ウィジェットが
    16,707 → 98,525 個まで線形に増加**。効くのは「全ウィジェットを走査する処理」で、
    テーマ再適用(`app.setStyleSheet()` は生きている全ウィジェットを再ポリッシュ
    する)やアイコンの一括更新がそれ。**同じテストが単独 0.79秒 → 165件中では
    66秒**になっていた。
    `tests/conftest.py` に autouse の `destroy_leftover_windows` を追加して解決。
    **`close()` だけでは足りない** — Qtは`close()`してもC++オブジェクトが生き続け、
    `deleteLater()`の予約もイベントループを回すまで実行されないため、
    `QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)` まで行う
    (実測: `close()`のみ 349秒→304秒、破棄まで **349秒→74秒**)。
    **conftestのautouseフィクスチャはテスト側のフィクスチャより先にセットアップ
    される=後片付けは後から走る**ので、自前で`close()`しているテストと衝突しない。
  - **収集を1プロセスに集約**。`run_tests_chunked.sh` はファイルごとに
    `pytest --collect-only` を起動しており、92ファイル×約2.8秒=**約255秒**を
    「テストを1件も実行しないまま」消費していた(一括なら5.3秒)。
    収集はテスト本体を実行しないので、チャンク分割の理由である蓄積は起きない。
    まとめての収集がそのファイルを落とした場合の保険として、単体収集は残してある。
  - **`test_settings_mixin.py` 234秒 → 31秒**。`_mutate_every_control` が約90個の
    コントロールを順に書き換えるたびに `_on_axis_setting_changed` →
    `_update_plot_appearance()`(tight_layout + draw)が走っていた。
    ラウンドトリップの検査対象は収集/適用であって途中の再描画ではないので、
    **プロジェクトへの保存は残したまま再描画だけ止める**(`_without_live_redraw`)。
  - **`CHUNK_SIZE` 30 → 150**。細かく切っていたのは蓄積対策だったが、その主因を
    断ったので大きいファイルは1プロセスの方が速い(`test_dataset_mixin.py` 435件:
    30件×15チャンク 308秒 → 150件×3チャンク 237秒)。チャンク数 150 → 98。
    **ファイル単位の分離自体は残す** — `test_export_preview_panel.py` の
    「全件パス後に終了処理でセグフォルト」があり、1プロセスにまとめると以降が
    道連れになるため。
  - テスト: `tests/test_suite_hygiene.py` を新設(8件)。**ここが壊れても
    「テストが失敗する」のではなく「スイートがじわじわ遅くなる」だけ**なので、
    後始末が効いていること・収集が1プロセスであること・再描画停止が外れて
    いないことを明示的に固定している。
  - フルスイート99チャンク・2,904 passed・0失敗(既知のWARNのみ)、**17分33秒**。

- **E-2(注釈の全削除→全再生成を、内容が変わっていなければ省く)、2026-09-15完了**:
  `MplCanvas._annotation_render_keys`(Axesごとの内容キー)を新設し、
  `_draw_annotations(..., allow_reuse=True)` のときだけ前回と比較して
  作り直しを丸ごと省く。
  - **再利用してよいのは `update_appearance_only()` だけ**。調べた結果、
    注釈を描く4経路のうち他の3つは Artist が既に死んでいる:
    `redraw_all`=`fig.clf()`、`_redraw_single_axis_no_draw`=`ax.cla()`、
    `add_free_axis`=新規Axes。**既定を `allow_reuse=False` にして**、将来の
    呼び出し元が何も考えずに安全側へ倒れるようにした(取り違えると注釈が消える)。
  - **キーには「結果に影響する入力」を全部入れる**(グローバル規約):
    注釈リストに加えて (1)**ダークモード** — テキスト/矢印の色は
    `_effective_text_color()` を通るので、これを落とすと「ダークモードにしたのに
    注釈の色だけ元のまま」になる、(2)**統計値アンカーラベルの確定テキスト** —
    この経路が `datasets` を受け取る唯一の理由が値の再計算なので、計算結果の
    文字列そのものをキーに入れる、(3)**インセットが参照するデータセットの
    色・線幅・不透明度・表示状態**。
  - **インセットが描くデータ本体はキーに含めない**。`update_appearance_only` は
    `_draw_data()` を呼ばない=「データは変わっていない」を前提に本体の描画も
    省いている経路なので、インセットだけ別の前提を置く必要がない
    (データが変わる操作は `ax.cla()` を伴う別経路を通る)。
  - **再利用しない経路でもキーは更新する**。しないと全体再描画の直後の1回が
    必ず無駄に描き直しになる。
  - 実測(20万点、`_draw_annotations` 1回あたりの中央値):
    インセット1個 **8.6ms → 0.01ms**、2個 14.8ms → 0.03ms、4個 **41.8ms → 0.03ms**。
    軸の書式スピンボックスを1つ動かすたびに走る経路なので、体感に直結する
    (外観更新全体に占める割合は、20万点+インセット1個で約8〜15%。
    `tight_layout()`と`draw()`が支配的なため、インセットが増えるほど効く)。
  - テスト: `tests/test_annotation_reuse.py` を新設(16件)。速度ではなく
    **「再利用してはいけない場面で再利用していないこと」**を主に固めている。
    フルスイート150チャンク・2,896 passed・0失敗(既知のWARNのみ)。

- **2026-09-15、新機能「よく使う色の名前付き登録」を実装**(ボード/ロードマップ
  外のユーザー要望)。用途は「複数の種類のデータで、同じ物質には同じ色を
  使いたい」。GUIモックアップを提示し、着手前に3点をユーザー決定:
  **保存先=QSettings(全プロジェクト共通)/一括適用も今回入れる/登録名の重複は禁止**。
  - `core/named_colors.py` を新設(GUI・Qt非依存の純ロジック)。キーは
    `named_colors_json`、**配列**で保存する(ユーザーの並び順がそのまま
    ポップアップの表示順になるため、辞書にして順序を失ってはいけない)。
    **既存の配色パレット(`custom_color_palettes_json`)とは別キー**。あちらは
    「系列に順番に割り当てる**色のリスト**」、こちらは「**1名前1色**」で別物。
    同居させるとパレット管理側の意味が壊れる。
    色の検証は`QColor`ではなく正規表現で行い、`QApplication`なしで単体テスト
    できるようにしてある。壊れた登録は**1件ずつ捨てて残りは読む**
    (設定ファイルが壊れたときに起動できなくなるより、登録が減る方がマシ)。
  - `gui/color_picker_widget.py`: スウォッチを押すと従来は直接`QColorDialog`が
    開いていたのを、**登録色の一覧+「この色を登録...」「色名の管理...」
    「その他の色...」のポップアップ**に変更(元々ツールチップが
    「クリックしてパレットを開く」なので挙動としても素直)。このウィジェットは
    **データセットの色とグラデーション終端色の両方**で使われているので、
    1箇所の実装で両方に効く。
  - `gui/dialogs.py`に`NamedColorManagerDialog`を追加(追加/編集/削除/並べ替え)。
    **OKを待たずその場で保存する**。ここでの操作は「登録簿を育てる」行為で
    プロットの見た目を変えないため、Cancelで巻き戻す必要が薄い
    (パレット管理側は「どれをアクティブにするか」の選択を伴うのでOK/Cancelを持つ、
    という違い)。
  - オーバーフローメニュー(⋯)に「登録した色を適用 ▶」を追加。N件への適用は
    `beginMacro`でまとめて**Undo 1回**で戻る(`_on_auto_assign_colors`と同じ型)。
    **★ 実装中に踏んだ罠**: 対象を絞らずに`beginMacro`/`endMacro`すると、
    Qtは**中身ゼロのマクロをそのままスタックへ積む**ため、「既にその色」の
    データセットしか選んでいないと「押しても何も起きないUndo」が1個増える。
    先に変更対象を絞ってから開始するよう修正し、回帰テストを付けた。
  - **登録は際限なく増やせるので、ポップアップに並べるのは先頭5件まで**
    (`POPUP_LIMIT`、ユーザー決定)。溢れたぶんは「すべての登録色... (N件)」から
    `NamedColorPickerDialog`(名前・色コードで絞り込める一覧)で選ぶ。
    色欄のポップアップと「登録した色を適用 ▶」の両方に同じ上限が効く。
    よく使う色は管理ダイアログの「上へ」で上位に持ってくればメニューだけで済む。
  - テスト: `tests/test_named_colors.py`を新設(55件)。
  - **2026-09-15、C-1とこの新機能をまとめてフルスイート検証済み**:
    149チャンク・2,880 passed・0失敗(既知の`test_export_preview_panel.py`
    終了時セグフォルトのみWARN)。コミット`db22e59`〜`f2f2140`をpush済み。

- **2026-09-14、実機フィードバックによるUI調整(C-1と同じ回で対応)**:
  - **押下フィードバックの色を青に統一**(「どのタブも押したときの色が緑だから
    青で統一して」)。ティール系`accent_soft`が残っていた4箇所
    (アコーディオン見出し×2・スピンボックスの上下ボタン・タブ追加ボタン)と、
    `accent`のままだったスプリッタのつまみを`selection_highlight`/
    `selection_accent`へ。**ティール系が残るのは操作フィードバックではない表現
    (`QProgressBar::chunk`)だけ**になった。
    `tests/test_theme.py`に、**トークン名ではなく展開後の実際の色**で
    「`:hover`/`:pressed`/`:selected`/`:checked`/`:focus`のどこにもティールが
    無い」を見る網羅テストを追加(将来トークンを経由せず直接書いても検出できる)。
  - **スクロールバーのハイライトは濃いグレー(`text_muted`)へ方針転換**。
    ここは実機フィードバックで**2度変わっている**: 1回目「緑のままだから青で統一」で
    `accent`→`selection_accent`、2回目「スクロールバーは青にハイライトよりも
    濃いグレーでハイライトがいいかも」で`text_muted`。スクロールバーは
    「今どこを選んでいるか」を示す選択表現ではなく掴む場所を示す操作部品、という
    整理。`text_muted`は通常時の`border_strong`に対しライトでは濃く・ダークでは
    明るくなるので、どちらのモードでもコントラストが上がる。
    既存テスト(青であることを固定していた)は削除せず、経緯を書いて書き換えた。
  - **ツールバーに「データセット操作」ボタンを追加**(「適当な名前でツールバーからも
    アクセスできるようにしたらいい気がする」)。C-2で整理した右クリックメニューは
    中身が豊富なのに右クリックでしか辿り着けず気づかれにくいため。
    - `_on_dataset_tree_context_menu()`から中身の構築を
      **`_populate_dataset_actions_menu(menu)`へ切り出して両導線で共有**する
      (片方だけに項目を足す壊れ方を防ぐ。テストで両者の一致を固定した)。
    - 右クリック側は毎回新しい`QMenu`を渡す使い捨て、ツールバー側は永続`QMenu`を
      `aboutToShow`のたびに`clear()`して詰め直す(選択状態で出し入れされる項目が
      あるため)。サブメニューのPython参照は`menu._graphica_submenus`に持たせる
      (PySide6がサブメニューを回収する既知の癖への保険)。
      **連続して開いても壊れないこと**を回帰テストで固定。
    - テスト: `tests/test_menu_restructure.py`に4件追加(計28件)。
      「どのセクションにも属さない迷子ウィジェットが無いこと」を直接見る
      テストを入れてある(takeRowしたまま足し忘れると、削除も警告もされず
      グループボックスの左上に重なって描画されるため)。
  - **B-4(専用テストの無い大きめのファイルにテストを追加)**:
    `tests/test_settings_mixin.py`(24件)と`tests/test_plugin_manifest.py`(21件)を
    新設。`load_plugin_manifest`は直接呼ぶテストが1件も無かった(間接的に通って
    いるだけ)ので全分岐を固めた。
    - **★ テスト整備中に実バグを1件発見・修正した**:
      `_apply_settings_to_ui_controls`(保存値の**復元**)が末尾で
      `_on_x_autoscale_changed()`(ユーザーがチェックを**外した瞬間**用に、
      現在表示中の軸範囲をスピンボックスへシードするハンドラ)を呼んでいたため、
      **オートスケールOFFで保存した軸範囲が、復元のたびに「いま画面に出ている
      範囲」で上書きされて失われていた**。手動で軸範囲を指定したプロジェクトを
      開き直す/サブプロットを切り替えるたびに起きる。
      実測では`x_min/x_max = 111.0/222.0` → `-0.05/0.05`。
      **X側だけが壊れY側は無事**という順序依存の壊れ方だった(先に走るX側の
      ハンドラが再描画を起こすが、その時点で軸にはまだ復元前の範囲が入っている。
      Y側はその再描画で既に復元後の値が軸へ反映済みなのでシードしても値が
      変わらなかった)。
      値を書き換えない`_refresh_x/y_autoscale_enabled_state()`を切り出し、
      復元経路はそちらを呼ぶよう修正。ユーザー操作時のシード(実機フィードバック
      由来の既存のバグ修正)は温存し、両方に回帰テストを付けた。
    - **C-1を意識した「自動で効き続ける」テストを2本入れてある**:
      `test_every_gathered_key_is_consumed_by_apply`(収集したキーを適用側が
      読んでいなければ落ちる。`inspect`でソースを検査するので将来キーを足しても
      自動で効く)と
      `test_changing_any_control_reaches_the_project_settings`(42ウィジェットを
      操作して値がプロジェクトまで届くか確認。**C-1でパネルを組み直して再配線を
      忘れたらここで落ちる**)。
    - `ui_setup_mixin.py`はC-2/C-3/C-4で新設した`tests/test_menu_restructure.py`
      (24件)がメニュー構築と`_collect_menu_actions`をカバーしており、
      B-4として追加のテストは書いていない。
  - **D-1(カテゴリ列による系列の自動分割、long形式データの取り込み)**:
    `core/analysis.py`に`split_dataframe_by_column()`を新設(純粋関数)し、
    コンテキストメニューの「データ処理」サブメニューに「列の値で系列に分割...」を
    追加した(行フィルタを条件の数だけ手作業で繰り返す代わりの操作なのでその隣)。
    - **グループの順序はファイル中の初出順**(pandasのgroupbyの既定である値の
      ソート順ではない)。測定順・濃度順のようにファイルの並び自体に意味がある
      ことが多く、そのまま保たれるほうが予測しやすいため。
    - 分割列が欠損(NaN)の行は除外し、**その件数をステータスバーに出す**
      (黙って減らすと「点が足りない」と気づきにくい)。
    - **元のデータセットは残す(非破壊)**。不要なら削除すればよく、削除も
      A-3でUndo可能になっている。
    - **色はアクティブなパレットから順に割り当てる**。`Dataset.color`の既定値は
      固定の`'#1f77b4'`なので、そのままだと全系列が同じ色になり分割した意味が
      ほとんど無くなるため(グラデーションにしたい場合は追加後にC-805の
      「カラーマップから自動配色」を掛ければよい)。
    - 追加は`AddDatasetCommand`経由で`beginMacro`にまとめ、**N件の追加が
      Undo 1回で戻る**。
    - 連続値の列を誤って選ぶと大量の系列ができるため、
      `SPLIT_BY_COLUMN_CONFIRM_THRESHOLD`(30)を超える場合は作る前に確認を挟む。
    - テスト: `tests/test_split_by_column.py`を新設(21件)。
      C-2で固定していた「データ処理」サブメニューの期待値も1項目追加で更新。
  - **C-2 / C-3 / C-4 / A-5(メニュー導線の整理、まとめて実施)**:
    - **C-2**: データセット右クリックメニュー(約30項目がほぼフラット)を
      「データ処理(9)/解析・注釈(4)/複数データセット(5)/エクスポート(3)/
      タブ操作(2)」の5サブメニューに整理。**トップレベルは12項目**まで減った
      (残したのはフォルダ操作・スタイルのコピー/貼り付け・再読み込み・削除など
      「1クリックで終わる頻出操作」)。選択状態によって中身が空になるサブメニュー
      (1件選択時の「複数データセット」等)は出さない。
      このメニューは右クリックのたびに作り直す使い捨てなので、メニューバー側と
      違い`self.xxx`への永続参照は不要(ローカルの`submenus`リストで保持)。
    - **C-3**: ファイルメニューのエクスポート系7項目を`エクスポート ▶`へ集約し、
      **22項目→15項目**に。色覚シミュレーションプレビューは「出力」ではなく
      「確認」の機能なので表示メニューへ移した。サブメニューは`QMenu`と
      `menuAction()`の**両方**を永続参照(`_export_menu`/`_export_menu_action`)。
    - **C-4**: ファイルメニュー先頭に「データファイルを開く(&D)...」を追加し、
      中央の「データ追加」ボタンと同じ`_on_add_dataset`へ繋いだ。**ショートカットは
      割り当てない**(Ctrl+Oは既に「プロジェクトを開く」が使っており、動かすと
      既存ユーザーの手癖を壊すため)。
    - **A-5**: 2Dマップ(`data_kind='2d_grid'`)ではウォーターフォール設定を
      チェックボックスごと隠す(描画の手前で1D経路から分離されるため何の効果も
      無い)。選択を2D→1Dへ戻すと再表示されることもテスト済み。
    - **★ 併せて対応: クイックアクセスのピン留め識別子の移行**。ピンの識別子は
      メニューの**パス全体**(`"ファイル(F) > 名前を付けてエクスポート(S)..."`)で、
      `_restore_quick_access_actions()`は一致しない識別子を**黙ってスキップする**
      設計。そのままC-3をやると既存ユーザーのピンがエラーも警告も無く消える。
      `_migrate_pinned_quick_access_ids()`を新設し、「末尾の項目名が一致する候補が
      現在のメニューにちょうど1つだけある」場合に読み替えて、結果をQSettingsへ
      書き戻す(同名候補が複数ある場合は誤爆を避けて触らない)。
    - **テスト側の対応**: `tests/test_dataset_mixin.py`の`_RecordingMenu`が
      サブメニュー化で壊れる(サブメニューも同じ差し替えクラスで作られるため
      `last_instance`がサブメニューを指してしまう)ので、第1引数が文字列かどうかで
      ルートとサブメニューを見分け、`added_texts`/`actions_by_text`は
      「自分+配下」を平坦化して返すように変更。これで既存16件のコンテキストメニュー
      テストは**1行も書き換えずに通る**。
    - テスト: `tests/test_menu_restructure.py`を新設(24件)。
  - **D-2(3列目の値による点の色分け)**: `plot_type` に
    `'Z-Color Scatter'`(定数 `core/dataset.COLOR_BY_COLUMN_PLOT_TYPE`)を追加。
    `z_col_combo` で選んだ列の値を `ax.scatter(c=...)` に渡し、`colormap`/`vmin`/`vmax`と
    カラーバーは2Dマップ(C-508/C-501)用の実装をそのまま流用する。
    - `Dataset.z_data` プロパティを新設(`x_data`/`y_data`と同じく**`visible_df`経由**)。
      `df`から直接取ると、1行でもマスクした時点で点と色の対応が1つずつずれる。
    - **plot_type値は保存ファイルにそのまま書き出される**ため、定数のコメントに
      「変更するな」と明記した(変更すると既存プロジェクトが未知の値になりLineへ
      フォールバックする)。
    - プロパティパネルは、Z列・カラーマップ・値域の3つを2Dマップと共用にし、
      グリッド固有(表示モード・等高線レベル・補間方法)は2Dのときだけ表示する
      よう `_update_2d_controls_visibility` を2系統に分けた。
    - Z列未設定/列が消えた/欠損値の方針`drop`で長さが食い違う場合は、単色の
      Scatterへフォールバック(Density Scatterのgaussian_kde失敗時と同じ方針)。
      長さ不一致だけは分かりにくい症状なのでログに理由を残す。
    - **カラーバーは1軸に最大1つ**なので、同じ軸に2Dマップがある場合は2Dマップ側を
      優先する(`gui/canvas.py`・`core/script_export.py`の両方で揃えた。スクリプト側は
      データセットの並び順に出力するため、先に「2Dがある軸」の集合を作ってから
      判定しないと画面と食い違う)。
    - **スタンドアロンスクリプト書き出し(C-1103)にも対応**。Density Scatterは
      gaussian_kde依存のためLineへ代替出力されるが、こちらは純粋なmatplotlib
      呼び出しなのでそのまま再現できる(生成スクリプトが実際に実行できることを
      テストで確認)。
    - **plot_type名の「長さ」にも制約があることを実地で踏んだ**: 当初
      `'Scatter (Color by Column)'`(25文字)にしたところ、`plot_type_combo`の幅が
      最長項目に合わせて広がり、それが属する`QFormLayout`の列幅を通じてフォーム
      全体に波及して、プロパティドックに**横スクロールバーが39px分出た**
      (CLAUDE.mdの「Designer-generated UI vs. runtime-constructed UI」節の警告
      そのもの)。フルスイートで
      `test_properties_dock_has_no_horizontal_scrollbar` と
      ダークモードのベースライン画像比較(差分2.003%、閾値2%)の2件が落ちて発覚。
      既存の最長項目`'Density Scatter'`と同じ15文字の`'Z-Color Scatter'`に
      改名して解消(レイアウトは一切変わらない)。定数のコメントにこの制約を明記した。
    - **未修正の潜在問題としてフラグ**: `register_plot_type()`でプラグインが
      登録する名前は任意長なので、長い名前を登録されると同じ横はみ出しが起きる。
      コンボ幅の上限設定(`setSizeAdjustPolicy`等)で根本対処できるが、見た目が
      変わりベースライン画像の取り直しが要るため今回のスコープからは外した。
    - テスト: `tests/test_color_by_column_scatter.py` を新設(24件)。
      `tests/test_plugin_panel_plot_type_gui.py` のコンボ項目一覧の期待値も更新。
  - **A-6**: 別セッション(worktree `.claude/worktrees/admiring-morse-96bbcf`、
    ブランチ`claude/admiring-morse-96bbcf`、コミット`a9809e7`)で実装・コミット
    済みだったが**masterへ未マージのまま停止していた**ため、ユーザーの指示により
    2026-09-09にmasterへマージした(`--no-ff`、競合なし。分岐後にmasterが
    `ui_setup_mixin.py`へ入れた変更は#120の+5行のみで無関係だった)。
    内容は`recent_files_menu`の`menuAction()`永続参照化(上記の
    `dock_layout_menu`修正と同じパターン)。マージ後、
    `test_main_window.py`(165 passed)・`test_quick_access_mixin.py`(21)・
    `test_help_mixin.py`(17)・`test_mouse_modes.py`(49)とフルスイートで
    リグレッションが無いことを確認済み。
    - **重複マージ防止のため、当該セッションへ`send_message`で通知済み**
      (そのセッションは`isRunning: false`で停止中だった)。
    - **残務**: マージ済みのworktree/ブランチ
      (`.claude/worktrees/admiring-morse-96bbcf`)は未削除。あわせて
      `Graphica_project/.claude/worktrees/dazzling-lichterman-b7b28b`が
      放置されている(masterに対し0 ahead/120 behind、独自コミットも
      未コミット変更も無し)。どちらもユーザー確認の上で片付けること。
  - **E-1**: インセット(拡大図)内の描画を、本体と同じLTTB間引き
    (項目C-1001)に通すようにした。`MplCanvas._downsample_for_inset()`を新設し、
    `_draw_annotations()`のinset分岐から、拡大範囲でフィルタした**後**の点数で
    判定して呼ぶ。実測で20万点+インセット1つの再描画が **0.349s → 0.199s**。
    - 本体の`_draw_data`と違い、**plot_typeによる出し分けは行わない**。
      インセット内はplot_typeに関わらず常に単純な折れ線として描く仕様のため、
      「マーカーの疎密自体が情報だからScatterは対象外」という本体側の理由が
      そもそも当てはまらない。Xが昇順という前提だけは本体と同じく守る。
    - あわせて`full_resolution`(エクスポートの「フル解像度」オプション)を
      `_draw_annotations()`へ通した。通さないと、フル解像度指定のエクスポートでも
      インセットだけ黙って間引かれるという新しい不整合が生まれるため
      (`redraw_all`と`_redraw_single_axis_no_draw`の2経路が渡す。
      `update_appearance_only`と`add_free_axis`はそもそも引数を持たない)。
    - テスト: `tests/test_inset_downsampling.py`を新設(13件)。
  - **A-3**: `core/commands.py`に`RemoveDatasetCommand`を新設(`AddDatasetCommand`と
    同じ「削除/復元のコールバックを受け取る薄いラッパー」形式)。実際の処理は
    `main_window._remove_dataset_items_with_undo()`に集約し、`_on_remove_dataset`
    (右クリック削除)と`_remove_datasets_without_confirmation`(C-905の別タブへ移動)の
    両方をここに通した。復元対象は3つ: `project.datasets`のリスト全体(=描画順、
    行単位ではなくリストごと差し戻す)、ツリー上の**親フォルダとその中での
    インデックス**、Datasetオブジェクトそのもの(同一インスタンスなのでスタイル・
    マスク・フィット結果もまとめて戻る)。取り外した`QTreeWidgetItem`はクロージャが
    参照を保持するため破棄されず、フォルダごと同じオブジェクトを差し戻せる。
    - **既知の非対称性**: 「別のタブへ移動」をUndoすると、このタブ側の削除だけが
      戻り移動先タブへの追加は戻らない(タブ=独立した`PlotterApp`で`undo_stack`も
      別のため)。結果として両タブに1件ずつ存在する状態になる。復元手段が全く
      無い従来よりはマシという判断で、仕様として受け入れた。
    - **着手中に別の危険を発見し、併せて修正**: `_load_project_from_path()`が
      **Undoスタックをクリアしていなかった**。`ProjectModel`のインスタンスは
      `load_project()`で使い回され中身だけが入れ替わるため、コマンド側から
      文書の入れ替わりを検出できず、**プロジェクトを読み込んだ直後にUndoすると
      読み込んだデータセット群が以前のものへ丸ごと置き換わる**。新設した
      `RemoveDatasetCommand`と既存の`ReorderDatasetsCommand`が、どちらも
      `project.datasets`をリストごと差し戻すため。読み込み成功時に
      `self.undo_stack.clear()`を追加して解消(文書を開き直したら履歴も切る、
      という素直な挙動でもある)。回帰テスト付き。
    - テスト: `tests/test_remove_dataset_undo.py`を新設(13件)。
  - **A-1 + A-4(同時実施)**: `MplCanvas`に積み重ね変換の記録
    (`_waterfall_transforms`、dataset_idごとに
    `{index, offset_x, offset_y, depth_scale}`)と、公開API
    `display_to_data()` / `data_to_display()` / `get_waterfall_transform()`
    を新設。スカラーもnumpy配列も受け、ウォーターフォール無効/未描画の
    データセットに対しては恒等変換になる。**A-1の4箇所**
    (範囲選択マスク・データカーソル・エディタ連動ハイライト・ピーク配置)を
    すべてこのAPI経由に変更した。
    - ピーク配置だけは扱いが2系統に分かれる: 初期値(`_pending_peak_guesses`)は
      フィット計算が生の`x_data`/`y_data`と突き合わせるため**データ座標**で保持し、
      仮マーカーはユーザーがクリックした**表示座標**に描く。右クリック削除の
      最近傍判定も、guessではなくマーカーArtistの実描画位置から読むように変更
      (でないと常に見当違いのマーカーが選ばれる)。
    - カテゴリX軸では描画側がXシフトを行わないため、`offset_x`は0.0として記録する
      (記録しないとXだけ二重にずれる)。
    - **A-4**: `visible`フィルタを3つの呼び出し側から`_draw_data()`の内部へ移し、
      積み重ねインデックスの採番だけを「非表示も含むリスト」で行うようにした。
      これで`redraw_all`/`update_single_axis`/`add_free_axis`の3経路すべてで
      同じ採番になり、非表示にしたトレースの段は空いたまま保持される
      (ユーザー判断どおり)。ベースラインとzorderの刻み幅も同じリストから求める。
    - **副作用として1件、既存の不整合を解消した**: `_draw_annotations()`へ渡す
      データセットのリストが、`redraw_all`だけフィルタ済み・他2経路は非フィルタ
      という不整合があり、統計値アンカーラベル(C-708)が「非表示にしただけの
      データセット」に対して経路によって`(データセットなし)`と表示されたり
      実際の値を表示したりしていた(エクスポートは`redraw_all`経由なので、
      非表示のデータセットに紐づくラベルが`(データセットなし)`で出力されていた)。
      3経路とも非フィルタに揃え、実際の値を表示する側に統一した。
    - テスト: `tests/test_waterfall_coordinates.py`(変換の単体・16件)と
      `tests/test_waterfall_interaction.py`(実際のGUI経路4箇所の回帰・10件)を新設。
  - **A-2 + B-1(同時実施)**: 7つの排他マウスモードの排他制御を
    `gui/mixins/mouse_mode_mixin.py`(新規、`MOUSE_MODES`登録簿 +
    `_deactivate_other_mouse_modes()`)に集約し、各mixinの手書きif連鎖
    (7ファイル×6分岐=42分岐)を1行の呼び出しに置き換えた(-124行/+43行)。
    **ボードにはA-2として「注釈モードだけが自由配置編集モードを解除しない」と
    記録していたが、実際は`CursorMixin`にも同じ抜けがあり、解除漏れは2件だった**
    (置換スクリプトが「解除していたモード数」を数えた結果、cursorとannotationだけが
    5、他5モードは6だったことで確定)。集約により両方が同時に解消。
    `tests/test_mouse_modes.py`を新設し、**42通りの全順序対**で
    「Xを有効にするとYが解除される(フラグ・ツールバーのチェック状態の両方)」を
    検証する(49 passed)。B-1はボード記載の「独立した`MouseModeManager`を新設して
    `activate(name)`に全部寄せる」案ではなく、**登録簿を持つ`MouseModeMixin`を
    `PlotterApp`の基底に追加する軽量版**を採用した(QActionの`triggered`接続を
    張り替えずに済み、「8つ目の追加＝登録簿に1行」という目的は同じだけ達成できる)。
    `CLAUDE.md`のmixin数(14→15)と「手書き42分岐」の記述も更新済み。
    **注意**: QActionは`toggled`ではなく`triggered`に接続されているため、
    `setChecked(False)`だけではスロットが再入しない。解除は「チェックを外す」と
    「`_toggle_*_mode(False)`を呼ぶ」の2段構えが必須(登録簿側で両方行っている)。

  **ユーザー判断が済んだ項目(2026-09-08)**:
  - **D-3**: 統計検定(P-402)は**プラグインとして実装する**方針に決定。
    コア機能への昇格は行わない。
  **改善ボードは D-3(プラグイン開発、ユーザー判断で保留)を除き全項目完了。**
  D-3(統計検定プラグイン)はユーザー判断で保留中。

- **2026-09-08、ユーザー指示のroadmap 16項目バッチ
  (#134/#138/#140/#141/#142/#145/#150/#157/#161/#80/#117/#139/#152/#154/#160/#162)を
  実装しやすい順に実装完了・全項目コミット/push済み**、同時に11項目
  (#81/#86/#99/#106/#131/#151/#155/#156/#143/#144/#158)をユーザー判断により
  除外確定(番号・行は保持、roadmap.html/`docs/dev/Graphica_CORE_BACKLOG.md`に
  理由注記済み、コミット`cbf11d0`)。roadmap.html/`docs/dev/CORE_FEATURES_PROGRESS.md`/
  ローカルの`backlog_detail.html`(Artifact)は全項目分反映済み。主なコミット:
  `63fc689`(更新通知/ラスタ警告/セーフモード確認)・`9cb54f5`(学術パレット/
  キャプション生成)・`244e51f`(mm単位/ジャーナルプリセット)・`8599e3b`
  (一括表示切替/密度散布図)・`4be79eb`(画像回帰は既存実装確認)・`b9698f4`
  (CVDシミュレータ)・`119a4d2`(レポート自動生成)・`f824eaa`(ドックレイアウト
  保存/読込/リセット)・`2bd8ff4`(インセット拡大図)・`507c262`(ピーク自動
  ラベル、衝突回避)・`4b8695d`(範囲選択のブリッティング高速化)・`c98ca60`
  (ProjectModelのシグナル化、最小スコープ、着手前にユーザーへ選択肢提示・
  承認を得てから実装)。
  **#80(C-005)は元のバックログの狙い通りの「全箇所シグナル化」フル
  refactorではなく、最小スコープ版(QObject化+`changed`シグナル+
  `notify_changed()`のみ追加、既存の`_update_plot()`直接呼び出し約38箇所は
  無変更)を選択**(コスト・リスクの大きい設計判断のため、着手前にユーザーに
  選択肢を提示し承認を得た)。
  **バッチ完了後の最終フルスイート(チャンク方式)で実際のリグレッションを
  1件発見・修正**: #152(C-911、ドックレイアウトのメニュー追加)が原因で、
  `_collect_menu_actions()`(コマンドパレット/クイックアクセス管理/
  ショートカット一覧が使う)を一度でも呼ぶと「ドックレイアウト」サブメニュー
  本体がPySide6側で破棄され、以後そのメニューにアクセスするたびに
  `RuntimeError: Internal C++ object already deleted`でクラッシュする不具合
  (`tests/test_quick_access_mixin.py`の3件で顕在化)。根本原因は、
  サブメニュー自体(`self._dock_layout_menu`)を永続参照として保持するだけでは
  不十分で、そのサブメニューを開くための`QAction`(`QMenu.menuAction()`)側も
  別途永続参照として保持しないと、`view_menu.actions()`を辿る一時参照が
  失われた際にPySide6がメニュー本体ごと破棄してしまう(実測確認、既存の
  「トップレベルメニューはmenuBar().actions()経由ではなくキャッシュ済み
  参照から辿る」というshiboken既知の癖の、一段深いレベルでの再発)。
  `self._dock_layout_menu_action`/`self._load_layout_menu_action`を追加して
  修正、回帰テストを`tests/test_main_window.py`に追加(コミット`8607665`)。
  **同時に発見した非クラッシュ性の別の潜在バグ
  (`recent_files_menu`の除外チェックが繰り返し呼び出しで時々失効し、
  コマンドパレット候補に「(履歴なし)」等がリークすることがある)は、
  当初スコープを絞るため別タスク(`task_9aeb6e2f`)としてフラグしていたが、
  2026-09-08に対応済み**: `dock_layout_menu`と同じ`menuAction()`キャッシュの
  パターンを踏襲し、`_create_menu_bar()`で
  `self._recent_files_menu_action = self.recent_files_menu.menuAction()`を
  永続参照として保持。`_collect_menu_actions()`の除外判定を、`action.menu()`が
  返すQMenuのidentity比較だけでなく、この永続アクションのidentity比較でも
  行うよう変更(identity失効を模擬する回帰テストを`tests/test_main_window.py`の
  `test_collect_menu_actions_never_leaks_recent_files`として追加)。
  `tests/test_main_window.py`(165 passed)・`tests/test_dialogs.py`(280 passed)・
  `tests/test_quick_access_mixin.py`+`tests/test_help_mixin.py`(38 passed)で
  リグレッションなしを確認。
  **修正後、フルスイート(チャンク方式、133チャンク)を再実行し、既知の
  `test_export_preview_panel.py`セグフォルト(WARN扱い)以外は0失敗で
  完走を確認済み**。roadmap.html/backlog_detail.htmlの両Artifactを
  最新版でrepublish済み、ユーザーへの完了報告(項目表・コミットハッシュ・
  Artifactリンク)も送信済み。**この16項目バッチは完全に完了。**

- **2026-09-08、roadmap #105(C-307 X軸アライメント)・#109(C-313 誤差伝播)・
  #113(C-503 階段プロット)・#115(C-505 ヒストグラム/KDE)・#127(C-608 列の
  単位メタデータ→軸ラベル自動生成)を実装完了**(詳細は
  `docs/dev/CORE_FEATURES_PROGRESS.md`末尾の該当行)。roadmap.htmlは更新済み
  (republish未実施、次のセッション開始時にpublish状態を確認すること)。
  あわせて実機フィードバック3件を修正: (1)`ColorPickerWidget`のカラー
  コード欄が`editingFinished`(Enter/フォーカスアウト)まで見た目に反映
  されなかった問題を、`textChanged`でのライブプレビュー追加により解消
  (確定・Undo履歴への記録は従来通り`editingFinished`のみ)。(2)マスク
  解除で軸範囲外の点が再表示された際、データ点ラベル(`ax.annotate`は
  既定`clip_on=False`)だけが枠外にはみ出てSVG/PDF等の出力に残る問題を、
  `clip_on=True`を明示指定して解消(マーカー自体は元々`clip_on=True`の
  既定で問題なかった)。(3)軸ラベルの表示/非表示を、テキストの有無とは
  独立したトグル(`x_label_visible`/`y_label_visible`、既定True)として
  追加(`main_window.py`のラベルプレビューwrapperにチェックボックスを
  新設、`settings_mixin.py`の`_gather_settings_from_ui`/
  `_apply_settings_to_ui_controls`/`_block_all_signals`・`canvas.py`の
  `_apply_appearance`・`core/script_export.py`の`_emit_appearance_calls`
  まで一貫して配線)。テキスト自体は保持したまま非表示にできる設計
  (再表示時に再入力不要)。
  commit `8d80044`(色ピッカー)・`14df5c7`(ラベルclip)・`93604f2`
  (Step/Histogram-KDE/軸ラベル自動生成/誤差伝播)まではpush済み。
  軸ラベル表示トグル・X軸アライメントの2件も、フルスイート(チャンク方式、
  0失敗・既知のtest_export_preview_panel.pyセグフォルトのみWARN)+
  test_dataset_mixin.py単体フル実行(410 passed)を確認の上でコミット・
  push済み。roadmap.htmlはrepublish済み(Artifact
  https://claude.ai/code/artifact/3305056d-6417-4056-8899-b5e2bca0c553)。

- **2026-09-03、roadmap #85(C-104)・#88(C-107)・#90(C-109)・#93(C-203)・
  #94(C-204)・#104(C-306)を実装完了**(詳細は`docs/dev/CORE_FEATURES_PROGRESS.md`
  末尾の該当行)。#104(C-306外れ値検出)はユーザー指示により、自動検出は
  行うが「検出結果をマスクに適用するか」は`OutlierDetectionDialog`の
  チェックボックス(既定OFF)でユーザーが明示的に選ぶ設計にした(自動では
  マスクしない)。フルスイート(157チャンク)完走・0失敗を確認し`48e97b9`で
  コミット済み(push試行中)。

- **2026-09-03、ユーザー指示によりroadmap #100/#107/#111/#114/#116/#118/#121/
  #122/#123/#126/#159を除外確定**(理由は`docs/dev/Graphica_CORE_BACKLOG.md`
  「低優先(ユーザー判断により不要、番号は保持)」節の該当行、および
  `roadmap.html`の各行タイトル注記を参照)。あわせて#133(C-706数式入力
  エディタ)・#149(C-906データセットのグループ/フォルダ管理)は既存実装
  (それぞれ`LabelEditDialog`のmathtextライブプレビュー+記号パレット、
  データセットリストの既存フォルダ機能)で満たされていることを確認し完了扱い
  とした(新規コード変更なし)。roadmap.html/backlog_detail.htmlは republish
  済み。

- **今回のセッションでroadmap #82(C-101)・#84(C-103)・#91(C-201)・
  #128(C-701)・#108(C-312)・#135(C-708)・#148(C-905)・#83(C-102)・
  #95(C-205)・#96(C-206)・#97(C-207)・#98(C-208)・#153(C-912)・
  #102(C-303)・#103(C-304)・#110(C-407)・#124(C-604)・#130(C-703)を実装完了**
  (詳細は`docs/dev/CORE_FEATURES_PROGRESS.md`末尾の「未分類の残り項目」節)。
  ユーザー指示(「pushは項目を実装するごとに実施して」)によりコミット・
  push運用に切り替え済み(#82/#84/#91/#128は`0c5e483`、#146は`6206423`、
  #108/#135/#148は`b1e2bb2`、#83/#95/#96/#97/#98/#153は`8a52f7a`、
  #102/#103/#110/#124/#130は`888eec6`でpush済み)。フルスイート
  (チャンク方式、117チャンク)は0失敗・既知のtest_export_preview_panel.py
  セグフォルトのみWARNで完走確認済み。
  #108/#135/#708実装時にC-701の副作用バグ(vspan/hspan混在時の
  `_try_delete_annotation_near`クラッシュ)を発見・修正済み(詳細は
  `docs/dev/CORE_FEATURES_PROGRESS.md`のC-708行)。
  #110(C-407)実装時、自作したバッチフィットのテストで「`QMessageBox.information`
  をモックし忘れると、offscreen環境でもモーダルdialogの`exec()`が実際に
  イベントループを無期限ブロックする」というテスト側のバグを発見・修正
  (本体側のバグではない、詳細は`docs/dev/CORE_FEATURES_PROGRESS.md`のC-407行)。
- **#146(C-903 スタイルペインター)・#96(C-206 列の算術変換)は既存実装確認で
  完了扱い済み**(それぞれ2026-09-02、C-903はユーザー確認済み)。
  「書式のコピー&ペースト」は#64(C-902、`_on_copy_dataset_style`/
  `_on_paste_dataset_style`)、「列の算術変換」は既存の「列の計算」機能
  (`_on_calculate_column`、`ColumnCalculatorDialog`)とそれぞれ機能的に
  同一のため、いずれも新規コード変更なし。詳細は`docs/dev/CORE_FEATURES_PROGRESS.md`
  のC-903/C-206行を参照。
- **#153(C-912 スタートアップ画面)は意図的にスコープを絞った**: 起動の
  たびに自動表示する変更はせず(起動シーケンスは壊れやすいと文書化されている
  ため)、既存の初回ウェルカムダイアログを拡張しつつ、「ファイル」メニューの
  「スタートアップ画面...」からオンデマンドで開ける形にとどめた。自動表示化を
  望む場合は別途相談してから着手すること。
- **#130(C-703 矢印のバリエーション拡張)実装完了により、「実装方向で検討中」
  節に残るのはC-704(スケールバー)のみ**(下記「実装方向で検討中」節参照)。
- **最優先(引き続き未解消)**: v1.3.5(タブ埋め込み順序修正)がMacで実際に
  直っているか、ユーザーからの実機確認待ち。あわせてv1.3.4で対応した3件
  (Arial Narrow等のNarrow/Condensed系フォント解決、軸min/max順序依存、
  エクスポートのコピー黒画像)もユーザーからの明示的な「直った」確認は
  まだ得ていない(バグ報告→修正→リリースの流れで進めており、動作確認の
  返答自体はこのファイルの更新時点でまだ受け取っていない)。次のセッション
  開始時に確認を求めるか、ユーザーから確認が来ていないか先に聞くこと。
- **C-913(グラフ書式の既定値設定)**: `docs/dev/Graphica_CORE_BACKLOG.md`の
  C-9節に記録済みだが未着手。着手前に、適用範囲(フォント/色/軸設定の
  どこまでを既定化するか)とUI(専用の設定ダイアログか、既存の設定パネルに
  「これを既定として保存」ボタンを足す形か)をユーザーと相談してから
  実装すること(CLAUDE.md項目14: コスト・リスクが大きい設計判断は着手前に
  選択肢を提示)。
- 「追加機能の開発」を継続する場合の次の候補: `docs/dev/CORE_FEATURES_PROGRESS.md`
  末尾の表・下記「実装方向で検討中」節(C-704のみ残存、C-703は#130で実装済み)・
  「効果◎で未実装のまま残っている項目」節を参照。番号での指示を待つ。

## 現在の状況(2026-08-17時点、最優先で読むこと)

**トラック3(3-1解析基盤→3-2性能・体験→3-3差別化機能→3-4大型投資)は
全区分が完了し、v1.3.0としてリリース済み。** 現在のブランチは`master`
(クリーン、pushも完了済み)。トラック3で切っていた`git worktree`
(`feature/performance-ux`等、多数)はいずれもマージ後に削除済み。

- **トラック3-1(解析基盤、全10項目)・トラック3-2(性能・体験、C-003/C-004の
  大型2項目含め全項目)・トラック3-3(差別化機能、6項目)は、いずれも
  2026-08-16までに完了・master統合済み**。実装の詳細ログは
  `docs/dev/CORE_FEATURES_PROGRESS.md`の該当トラック節を参照(このファイルには
  再掲しない)。
- **トラック3-4(大型投資)、2026-08-17に完了**:
  - C-508(ヒートマップ)/C-501(カラーバー)/C-510(散在データ補間)/性能設計
    (Phase1)、C-509(等高線図、Phase2)、C-511(2Dマップからの1Dスライス抽出、
    Phase3)は全て実装・テスト・フルスイート(Phase1完了時・Phase2+3完了時の
    各節目で実行、いずれも失敗ゼロ)を経てmaster統合済み(PR #12, #13)。
  - **C-605(軸の中断)はユーザー判断によりスキップ確定**(2026-08-16)。
    「Graphicaで作った図はイラレで最終調整する」運用が前提のため、フル
    パリティ実装の工数・リスクに見合わないと判断。バックログ上はID・行を
    保持したまま`docs/dev/Graphica_CORE_BACKLOG.md`の低優先索引セクションに
    記録済み。
  - `docs/dev/roadmap.html`の#75/#76/#77/#78(C-508/C-509/C-501/C-511)は
    `true`に更新・republish済み。#79(C-605)は上記の理由注記付きで`false`
    のまま(実装しない意思決定であり、未着手ではない)。

**リリース**: https://github.com/STsuruga/Graphica/releases/tag/v1.3.5
(`core/version.py`は`1.3.5`)。Windows exe・macOS `.app`(未署名、Apple
Silicon/arm64のみ)の両方をビルド・添付済み。CI
(`.github/workflows/build.yml`)がgreenであることを確認済み(今回はpush
トリガーの遅延なく即座に起動)。
直前のv1.3.4 (https://github.com/STsuruga/Graphica/releases/tag/v1.3.4)、
v1.3.3 (https://github.com/STsuruga/Graphica/releases/tag/v1.3.3)、
v1.3.2 (https://github.com/STsuruga/Graphica/releases/tag/v1.3.2)
も両OSビルドgreenで公開済み。**v1.3.0の主な内容**は`CHANGELOG.md`の
v1.3.0節参照(トラック3全体の集大成: フィット機能拡充・2Dマップ新機能・
provenance追跡・スクリプトエクスポート・性能改善)。

**v1.3.5(2026-08-27、v1.3.4の直後にパッチリリース)**: 実機(Mac)からの
新規報告2件のうち、緊急度の高い方(「タブを増やしたときに増やしたタブが
何も操作できない」)を修正してリリース。もう1件(書式フォーマットとは別に
「アプリ起動時のグラフ既定値」を設定できるようにしてほしい、Win/Mac両方)は
設計が必要な新機能のため、`docs/dev/Graphica_CORE_BACKLOG.md`のC-913として
記録し、今回のリリース対象からは外した。詳細は`CHANGELOG.md`のv1.3.5節。

**技術的な学び(タブ埋め込みの不具合)**: `gui/main_app_window.py`の
`add_new_project_tab()`は、各タブ用に独立した`QMainWindow`(`PlotterApp`)を
`QTabWidget`へ埋め込む際、「ウィンドウフラグを`Qt.Widget`に変更→
`addTab()`でreparent」の順で処理していた。フラグ変更が親を持たない状態で
行われ、その後別途reparentされるという2段階の遷移になり、ネイティブ
ウィンドウハンドルの生成・破棄が余分に発生していた。Windowsでは表面化
しなかったが、macOS(Cocoa)は敏感なことが知られている。**reparentを
先に行い、最終的な親が確定してから1回だけフラグを変更する**順序に修正。
ヘッドレス環境では実際のクリック応答性までは検証できないため、有力な
候補への対応として実施し、次回Macでの実機確認待ち。**今後、QMainWindowや
その他「本来トップレベルなウィジェット」を子ウィジェットとして埋め込む
機能を追加する際は、reparent→フラグ変更の順序を守ること。**

**v1.3.4(2026-08-27、v1.3.3の直後にパッチリリース)**: 実機(Mac)での
利用中に報告された複数の不具合(軸min/max順序依存バグ、Arial Narrow等の
Narrow/Condensed系フォントが反映されない、エクスポートのクリップボード
コピーが透過ON時に黒画像になる、QGroupBoxタイトルの見切れ)+目盛り数値の
小数桁数指定機能(新規)。詳細は`CHANGELOG.md`のv1.3.4節。バージョンは
直近の前例に倣いpatchバンプ(1.3.4)。

**技術的な学び(Arial Narrow問題の真因)**: Windows上の「Arial Narrow」
本体(`ARIALN.TTF`)は、matplotlibのフォントキャッシュに
`family="Arial", stretch="condensed"`として登録されており、
「Arial Narrow」という名前のファミリーとしては一切存在しない(GDIの
伝統的なスタイルリンク方式)。文字列そのままで`findfont()`すると解決
できず、matplotlibは既定フォントへ静かにフォールバックする。対策として、
末尾のNarrow/Condensed等のキーワードを切り離しfamily+stretchで再解決を
試みる関数を追加(`gui/mixins/settings_mixin.py`の
`_resolve_font_family_for_matplotlib()`)。**今後、複合名を持つOSフォントを
扱う機能を追加する際は、文字列一致だけに頼らずfamily+stretch/weight/style
等の属性ベースでの解決を検討すること。**

**運用上の学び(重いGUIテストスイートの単一プロセス劣化、実際に発生)**:
CLAUDE.mdに記録済みの既知の環境制約が実際に発生した実例。全1954件・
67ファイルを`pytest -q`一発で実行したところ、CPU時間は着実に増え続けて
いた(ハングではなく本当に計算していた)にもかかわらず、1時間経っても
完走しなかった(プロセスメモリは5.8GBまで膨張)。対策として
`scripts/run_tests_chunked.sh`(既存)と同じ考え方で、ファイル単位に
新規プロセスを起動するチャンク方式に切り替えたところ、正常に完走した
(セグフォルト1件を除き全件パス、詳細は下記)。**教訓: 「CPU時間が
増え続けている=健全」という判定だけでは不十分。全体の所要時間が
過去の実績(このプロジェクトでは25〜30分)を大幅に超えた場合は、
ハングでなくとも「単一プロセスでの実行を疑い、チャンク方式に切り替える」
判断を優先すること。**

**既知の問題として確認・記録(新規)**: `tests/test_export_preview_panel.py`
は、全34件PASSした後にプロセス終了処理で確実にセグメンテーションフォルト
する(3回再現、exit 139)。`git stash`でv1.3.3時点のコードに戻しても同じ
箇所で再現するため、**今回のセッションの変更とは無関係の既存の環境依存
問題**と確認済み。テストランナー側は`exit code`だけでなく「N passed」の
サマリー行の有無で成否を判定すること(既存の教訓の実例が増えた形)。

**運用上の学び(pushトリガーの遅延+concurrencyによる誤キャンセル)**:
v1.3.4のリリースpush後、`gh run list`で13分待っても対応するCI実行が
一切現れなかった(Actions自体は有効、`workflow_dispatch`での手動起動は
即座に成功したため、Actions基盤自体の問題ではないと判断)。手動起動した
ビルドを監視していたところ、14分経過時点で本来のpushトリガーのビルドが
遅れて出現し、`.github/workflows/build.yml`の
`concurrency: group: build-${{ github.ref }}, cancel-in-progress: true`
設定により、同じref(master)への実行だったため手動起動分が自動
キャンセルされた。真因はGitHub側のwebhook配信遅延(push自体は
`git ls-remote`で即座に反映確認済みだった)と推測されるが、確定は
できていない。**教訓: pushしてもCI実行が現れない場合、まず
`workflow_dispatch`で手動起動して基盤自体の健全性を切り分け、その後も
`gh run list`を数分おきに確認し続けること(遅れて本来のpushトリガーが
出現し、concurrency設定により手動起動分と衝突・キャンセルされることが
ある)。タグpush分(`refs/tags/v*`)はmasterとは別のconcurrencyグループ
なので、両方が必要な場合は個別に確認すること。**

**v1.3.3(2026-08-19、v1.3.2の直後にパッチリリース)**: v1.3.2で追加した
「目盛/目盛数値の表示切替」機能へのユーザーからの追加フィードバック2件
(「メモリと数字の表示非表示がちゃんと切り替わらない」「X軸Y軸一括じゃ
なくてそれぞれで設定できるように」に対応。詳細は`CHANGELOG.md`のv1.3.3節。

**技術的な学び(表示切替バグの根本原因)**: matplotlibの`ax.tick_params()`が
設定した値は`ax.cla()`を挟んでも保持され続ける(既定値に戻らない)。
「Falseの時だけ明示的に隠す」という実装(v1.3.2で導入)は、既存のAxesを
使い回す軽量再描画パス(`update_appearance_only`等)で「一度非表示にすると
二度と表示に戻せない」というバグを生んだ。修正は常にTrue/Falseを明示的に
設定する形にし、軸共有(`share_x_axis`/`share_y_axis`)による内側の目盛数値
抑制は`_apply_appearance()`の"後"に適用する順序へ統一した。**今後、
Axesの状態を`tick_params()`等で変更する機能を追加する際は、「既定値では
何もしない」という設計が軽量再描画パス(Axesを作り直さない経路)でも
正しく動くかを必ず確認すること。**

**運用上の学び(CI監視Monitorの誤検知、2回連続で発生)**: v1.3.2リリース時、
CI完了をポーリングするMonitorスクリプトが実際には13分で正常完了していた
CIを「45分経過してもスタックの可能性」と誤検知した。当初「`cd`が日本語
パスで効いていない」と推測したが、v1.3.3リリース時に同じパターンの
Monitorを組んだところ`jq: command not found`のエラーが即座に出た
(**MonitorツールのシェルにはjqがPATHに無い**。対話的なBashツール呼び出し
とは別のシェル環境であるため)。真因は`cd`ではなく`jq`未導入だった。
**教訓: MonitorツールでCI状態等をポーリングする際は`jq`に依存しない
(素の`gh run list`のテキスト出力を`grep -E "in_progress|queued"`で
判定する等)。また「N分おきに進捗を報告して」という指示であっても、
状態文字列に経過時間を含めて差分比較すると毎回「変化あり」と誤判定し
通知が過剰に頻発する(v1.3.3で実際に発生、30秒おきに通知が来た)。
1回だけの完了通知で十分な場合は、Monitorではなく`Bash`の
`run_in_background: true`+`until`ループ(条件が満たされたら終了する
コマンド)を使う方が適切。**

**v1.3.2(2026-08-19、3時間後の予約実行タスクとして自動実施)**: v1.3.1の
リリース後、ユーザーが実機で使いながら見つけたバグ・改善要望を21件まとめて
一度に送信し(「以上」で修正開始の合図)、フルスイートは修正完了後にまとめて
実施する運用で対応した回。加えて、修正完了後に別途「ウォーターフォールの
オクルージョンで軸枠/目盛が隠れる」「オクルージョンをon/off切替可能に」の
2件が追加報告され、同じ回に含めて対応。さらに「3時間後に、中断作業の再開→
exe化特有バグの洗い直し→修正→フルスイート→リリース(オンライン公開まで)を
自律的に実行して」という予約実行(`CronCreate`の1回限りジョブ)が指示され、
実際に3時間後に発火してリリースまで完遂した。詳細は`CHANGELOG.md`のv1.3.2節、
実装の経緯は本セッションの会話ログを参照。**バージョンはv1.2.1/v1.3.1の
前例(規模感で判断)に倣いpatchバンプ(1.3.2)とした。**

このリリース作業中の「exe化特有バグの洗い直し」で実際に1件発見・修正:
`graphica.spec`の`hiddenimports`に`scipy.interpolate`/`optimize`/`signal`は
既に(単純importにも関わらず)明示列挙されていたが、同じ理由で必要な
`scipy.sparse`/`scipy.sparse.linalg`/`scipy.integrate`/`scipy.special`/
`scipy.stats`(ベースライン補正ALS法・区間積分・Voigtフィット・列の要約統計量が
使用)が漏れていた。SVGバックエンドの件と同種の、開発環境では気づかず
exe/appビルドで初めて顕在化するクラスの不具合。`tests/test_graphica_spec.py`を
新設し、`graphica.spec`をASTで静的解析してhiddenimports/datasの内容を検証する
回帰テストを追加した(PyInstaller自体が無いテスト環境でも壊れないよう、
spec自体はexecしない設計)。

**今回の21件の内訳**(詳細は`CHANGELOG.md`のv1.3.2節):
- クラッシュ修正4件(カテゴリ軸混在型データ、連鎖するQMenuエラー、
  フォント欠落によるtight_layout()クラッシュ、単位変換第2X軸のMAXTICKS暴走)
- exe化/パッケージング1件(SVG/PDFエクスポートのbackend_svg等
  ModuleNotFoundError、後述のscipy分と合わせて計2件)
- パフォーマンス2件(起動時間約20%短縮、ミニマップ操作の重さ)
- UI/UX papercut多数(グリッドスピンボックス見切れ、記号パレット、
  ツールバー日本語化、文字装飾の異常な重ねがけ、未選択時ポップアップ、
  ボタンの押しっぱなし色、スクロールバー色、SVGコピー、オートセーブ書込先)
- 新機能4件(上書き保存/名前を付けて保存の分離、データセットフォルダの
  名前変更・一括表示切替、目盛/目盛数値の表示切替、データエディタの
  タスクバー化+再クリックで最前面)
- 追加報告2件(ウォーターフォールのオクルージョンzorderバグ、on/off切替)

**v1.3.1(2026-08-17、v1.3.0の直後にパッチリリース)**: ユーザーからの
「エクスポート時に表示用の間引きを無効化したい」という依頼をきっかけに、
「名前を付けてエクスポート」「バッチエクスポート」「エクスポートプレビュー」
の3箇所に「フル解像度でエクスポート(間引きなし)」オプションを追加。この
実装作業中、レビューと精査を重ねる過程で同じ系統(表示専用の変形処理が
plot_typeや状態を確認せずに適用されている)のバグを計7件発見・修正した:
LTTB間引き/平滑化がScatter・Bar・Areaに誤って適用される問題、データ
カーソルが平滑化曲線をクリックすると無関係な行を選択する問題、ウォーター
フォールが文字列カテゴリX軸(Bar)でクラッシュする問題、誤差の「帯」表示が
Bar/Areaでも選べる問題、ポイントラベルがLTTB間引きと組み合わさると
無関係な値を表示する問題(非デフォルト設定時のみ)。詳細は
`CHANGELOG.md`のv1.3.1節、実装の経緯は本セッションの会話ログを参照。
バージョン番号は当初1.4.0(minor)としたが、v1.2.1の前例(macOS対応という
新機能を含みつつpatchバンプだった)に照らし、ユーザー指摘を受けて1.3.1
(patch)に訂正した — **このプロジェクトのバージョニングは厳密なsemverでは
なく、リリースの規模感で判断する運用**であることに注意。

**このリリース作業中に発見・修正した実バグ**: `scripts/run_tests_chunked.sh`
が`mapfile`(bash 4以降の機能)を使っていたため、macOS標準搭載のbash 3.2
(Appleが GPLv3 回避のため独自に古いバージョンを維持)ではCIの「テスト実行」
ステップが`mapfile: command not found`で失敗していた(WindowsもローカルGit
Bashも新しいbashを積んでいるため、これまで気づかれていなかった)。
`while IFS= read -r line; do target_ids+=("$line"); done < "$c"`という
bash 3.2互換のループに置き換えて解消(コミット`a4d2f12`)。**今後
`scripts/run_tests_chunked.sh`を変更する際は、bash 3.2(macOS)でも動く
構文かどうかを意識すること**(配列操作は`+=`での追加は使えるが、
`mapfile`/`readarray`は使えない)。

---

## 次にやること: 未分類項目(トラック3完了後の残りバックログ)への着手

**ユーザーの意向: この先は別チャットセッションで再開する予定。** 新しい
セッションを始める際は、まずこのファイルとこの節を読むこと。

`docs/dev/Graphica_MASTER_SCHEDULE.md`のトラック3-4節が明記する通り、
「未分類の残り項目」は`docs/dev/Graphica_CORE_BACKLOG.md`の3-1〜3-4いずれにも
割り当てられなかった項目群で、優先度は各項目の「効果」列(◎大半のユーザーが
日常的に使う / ○使う人が多い / △ニッチだが刺さる)を参照して適宜拾ってよい、
という運用。**この方針に従い、今回のセッションで以下の絞り込みを済ませた**
(実装はまだ何も着手していない、着手前の棚卸しのみ):

### 除外確定(ユーザー判断、2026-08-16。実装しない)

以下12項目は、`docs/dev/Graphica_CORE_BACKLOG.md`の「低優先(ユーザー判断により
不要、番号は保持)」索引セクションに理由付きで記録済み(番号・元の行は削除
せず保持、🔽マーカー付き)。共通する判断軸は「Graphicaで作った図はイラレ
(Illustrator)で最終調整する運用が前提のため、データに連動しない装飾・
書式は代替手段がある」:

- C-106(ファイル監視・自動リロード)、C-108(プロジェクト差分比較)、
  C-202(欠損値補間)、C-211(データ点のGUI直接ドラッグ補正)
  ※これらは2026-08-16、より前の時点での既存の除外決定(C-605より前)
- C-605(軸の中断、上記トラック3-4参照)
- C-513(ハッチング/テクスチャ→イラレの塗りパターンで代替可能)
- C-606(マルチY軸→既存のC-601軸共有で縦に並べる方が可読性も良く代替可能)
- C-702(図形要素の挿入→データに連動しない装飾はイラレで代替可能)
- C-705(画像・ロゴの重ね合わせ→イラレの方が高機能)
- C-709(注釈のz-order制御ダイアログ→イラレのレイヤーパネルで代替可能)
- C-710(注釈の自動整列・等間隔配置→イラレの整列/分布パネルで代替可能)
- C-904(カラー・フォントの一括置換→イラレでの最終調整が前提のため必要性低)

### 実装方向で検討中(コストが低ければ着手してよい、ユーザー承認済み)

- **C-703(矢印のバリエーション拡張: 両端/曲率/ブラケット)は#130で実装済み**
  (2026-09-02、詳細は`docs/dev/CORE_FEATURES_PROGRESS.md`のC-703行)。
- **C-704(スケールバー)**: 顕微鏡像・2Dマップ向け。コストが低ければ実装
  方向。まだ未着手。

### 「効果◎」で未実装のまま残っている項目(優先度が高い候補、次のセッションで
最初に検討すべき)

`docs/dev/Graphica_CORE_BACKLOG.md`で効果列が◎(大半のユーザーが日常的に使う)
かつ、まだ3-1〜3-4のどのトラックにも組み込まれておらず、上記の除外/実装
方向にも含まれていない項目のうち、**未着手のまま残っているのはC-802のみ**
(C-101/C-103/C-201/C-312/C-701/C-708/C-903/C-905はいずれも2026-09-02までに
実装済み、詳細は`docs/dev/CORE_FEATURES_PROGRESS.md`末尾の表を参照):

- **C-802は要再検討**: 当初「クイックウィン」候補として挙げたが、
  ベクター(SVG/PDF)出力はイラレ側で損失なくリサイズできるため、
  Graphica側での正確なmm単位エクスポートサイズ指定の重要性は当初想定より
  低いと、このセッション内で自己修正済み。次のセッションで着手可否を
  再確認すること。
- **C-1204(画像回帰テスト基盤)は要確認**: `tests/test_gui_style_regression.py`
  として実装済みのH-5(GUIモダン化のベースラインPNG比較)と機能的に重複
  している可能性が高い。着手前に、C-1204が求める範囲(グラフ描画自体の
  画像回帰か、UIウィジェットの見た目か)とH-5の既存カバレッジを比較し、
  本当に追加実装が必要か確認すること。
- C-501(カラーバー)は上記の通りトラック3-4で実装済みのため、この候補
  リストからは除外(重複記載を避けるため明記)。

### トラック4(プラグイン本体開発)は再開済み・プラグインは別リポジトリ(2026-09-13、改善ボード D-4)

**★ 方針転換(ユーザー判断): プラグインは本体リポジトリの`plugins/`ではなく、
種類ごとに独立したGitHubリポジトリで開発する。** 命名は`graphica-plugin-<name>`。
本体の`plugins/`に残すのは`example_plugin`(APIの使い方を示す同梱サンプル)だけ。
詳細な構成・テストの走らせ方は`docs/dev/PLUGIN_DEVELOPMENT_PROGRESS.md`の
「開発の場所」節を参照(雛形は下記のelement-constantsリポジトリ)。

- **P-805(元素・物理定数テーブル)は別リポジトリへ移設済み**:
  https://github.com/STsuruga/graphica-plugin-element-constants
  一旦masterへマージ(`71e4f3c`)したが、方針転換に伴いrevertして切り出した。
  移設先ではテスト16件が通っている(本体を`pip install -e`した状態。
  本体が無い環境ではデータ検索の12件だけが走り、残り4件はskip)。
  本体リポジトリの`plugins/element_constants/`と
  `tests/test_element_constants_plugin.py`は削除済み。
- **本体が`pip install -e`できることが前提になった**。`Graphica_project/pyproject.toml`
  が`core`/`gui`/`gui.mixins`/`models`をトップレベルパッケージとして公開している
  ため、外部リポジトリからでも`from core.plugin_testing import FakeGraphicaPluginAPI`
  が使える(CLAUDE.mdは「pyproject.tomlは無い」と書いていたので訂正済み)。
- **配布はzipのみ**。`plugin_search_paths()`は`if not is_frozen()`のときだけ
  本体の`plugins/`を探索するため、**外部リポジトリのプラグインを利用者へ届ける
  経路はzipインストールだけ**。各プラグインリポジトリが`scripts/build_zip.py`を
  持ち、作ったzipが実際に`install_plugin_zip()`で入ることをテストで固めてある。
  本体側にも`scripts/build_plugin_zip.py`(`example_plugin`用)を追加した。
- **★ ボードの記述に誤りがあった**: 「P-101(JCAMP-DX)の『パーサのみ実装』は
  どのブランチにも痕跡が無い」と記録していたが、これはブランチだけを見ていた
  ためで、**worktreeに未コミットのまま`plugins/jcamp_dx_importer/parser.py`
  (221行)が残っていた**。このセッションで放置worktreeを2つ削除しており、
  確認せずに消していれば失われていた。`feature/plugin-track4`に
  WIPコミット(`e6f5a7e`)として退避・pushしてある。
  **まだ動くプラグインではない**(`plugin.json`も`__init__.py`も無いため
  PluginManagerは認識しない)。P-101着手時はここから取り出して
  `graphica-plugin-jcamp-dx`(仮)へ移すこと。

**ブランチの現状**: `feature/plugin-track4`(worktree
`PlotterApp-plugins`)にはP-101のWIPだけが残っている。**削除しないこと。**

**★ プラグイン開発自体は後回し(2026-09-13、ユーザー判断)。** D-4の整理
(方針決定・P-805の移設・JCAMPパーサの退避・ドキュメント更新)までで区切り、
**D-3(P-402 統計検定プラグイン)は未着手のまま保留**にする。
土台は整っているので、再開時は`docs/dev/PLUGIN_DEVELOPMENT_PROGRESS.md`の
「開発の場所」節を読めばそのまま始められる。
**未分類項目(トラック3後の残り)とは独立した別トラックなので、混同しないこと。**

---

**過去の完了作業の詳細**(H-5画像回帰テスト実装・背景Agentによるバグ監査
19件・テストカバレッジ70%→97%への引き上げ・H-0〜H-4のGUIモダン化の
詳細など)は、このファイルの後半に引き続き記録が残っている(このファイルは
本来「現在地のみ」を保つ運用だが、`docs/dev/GUI_MODERNIZATION_PROGRESS.md`側に
まだ転記できていない詳細があるため、当面はここに残す)。**機能追加が目的の
新しいセッションでは、この「現在の状況」節・「開発の進め方」節・
「既知の注意点」節を読めば十分で、後半の詳細な完了履歴(H-0以降)を
読む必要は基本的に無い。**

**作業中に判明した重要な環境上の注意点(今後も踏まえること)**:
- **`_make_isolated_plotter_app`で毎回フルの`PlotterApp`(matplotlib
  Figure・Qtウィンドウ一式)を構築するテストを、1つのpytestプロセス内で
  数十〜100件以上連続実行すると、蓄積したQt/matplotlibリソースにより
  1テストあたりの所要時間が徐々に増大し、実質的に完了しなくなる**
  (`test_dataset_mixin.py`164件を1プロセスで流したところ、90分のCPU時間を
  消費してもまだ完走しなかった。一方、28件程度のチャンクに分割し、
  チャンクごとに新規プロセスで実行すると、チャンクあたり約4分で安定して
  完走した)。これはテストのロジック自体のバグではなく、環境側の制約
  (Qtオブジェクトが明示的に`close()`/`deleteLater()`されないまま
  プロセス内に蓄積することが一因と推測)。**フルスイートやこの種の
  重いテストファイルを再実行する際は、1プロセスに全部流し込まず、
  ファイル単位(30件超なら30件ずつのチャンク単位)で新規プロセスに
  分割して実行し、`pytest-cov`の`--cov-append`で結果を積み上げるか、
  `coverage combine`で複数の`.coverage.*`ファイルを結合すること。**
- サブエージェント(Agentツール)は、自分が起動したバックグラウンドの
  bashプロセスやMonitorの完了通知を待てず、「待ちます」と言って
  そのままターンを終えてしまう挙動を何度も示した(オーケストレーター
  である自分とは異なり、サブエージェントはバックグラウンドタスクの
  完了通知で自動的に再開されない)。この種の機械的な並列実行タスクは、
  Agentツールを介さず自分自身の直接的なバックグラウンドBash呼び出し
  (`run_in_background: true`)で行う方が確実。

ユーザーは続けて「一旦パブリッシュしたい、手順をまとめておいて実行はしない
で」とも指示している。`docs/dev/RELEASE_CHECKLIST.md`(新設)に手順のドラフトを
まとめてあるが、**いずれの手順も実行していない**(PR作成・バージョン更新・
タグ付け・ビルド等は一切未着手)。

### 今回のバグ監査で見つかり、修正したもの(19件、それぞれに回帰テスト追加)

**重大(データ破損・クラッシュ)**:
- `core/dataset.py`の`restore_rows()`が`reset_index(drop=True)`していたため、
  それ以前に別の行が永久削除されていた状態で削除→Undoすると、既存の全行の
  ラベルがずれ、他のUndoコマンドが誤った行を書き換える/ゴースト行を生成する
  実データ破損バグ。`delete_rows()`と同じ理由で`reset_index`を削除して解消。
- `gui/main_window.py`: バックグラウンドでファイル読み込み中(`DataLoadWorker`
  がまだ`isRunning()`)にタブ/アプリを閉じると、実行中のQThreadが破棄され
  Qtがプロセスをfail-fast abortさせるハードクラッシュ(他タブの未保存データ
  も道連れ)。`closeEvent`で読み込み完了までブロッキング待機するよう修正。

**高(サイレントな機能破壊・データ不整合)**:
- `core/dataset.py`の`add_row()`: マスクした行をそのまま永久削除すると
  `masked_row_indices`に欠番が残り、後で追加した新規行が同じラベルを再利用
  してグラフ/フィットから消える。`delete_rows()`で欠番を掃除するよう修正。
- `gui/mixins/cursor_mixin.py`: データカーソルをOFFにすると、無関係な
  「クリックでデータセットを選択」機能(項目35、常時有効)まで巻き添えで
  効かなくなっていた(matplotlibのpickerフラグを誤って共有していたため)。
- `gui/mixins/layout_edit_mixin.py`: 自由配置レイアウトのドラッグ中に
  マウスがウィンドウ外に出てボタンを離すと、`button_release_event`が届かず
  「幽霊ドラッグ」状態が残留し続けた。`figure_leave_event`で確定処理をする
  よう修正。
- `gui/mixins/settings_mixin.py`/`layout_edit_mixin.py`: サブプロットグリッド
  を縮小すると、削除された番号を`subplot_target`に持つデータセットがどの
  軸にも描画されずサイレントに消えていた(エクスポート画像からも消える)。
  存在する最後のサブプロットへ割り当て直すよう修正。
- `gui/mixins/ui_setup_mixin.py`: 複数タブを開いた状態で片方だけダーク
  モードを切り替えると、Qtの共有QSSは即座に反映されるのに、他のタブの
  matplotlib配色・アイコン・メニューのチェック状態が古いまま取り残される
  「二重人格」状態になっていた。`_sync_dark_mode_to_sibling_tabs()`を新設。
- `gui/data_editor.py`: bool型の列のセルに"False"と入力しても、
  `np.dtype(bool).type("False")`が空文字列以外を全てTrueとして解釈するため
  実際にはTrueのままになっていた(「列の計算」の比較式から作られるbool列
  で実際に到達しうる)。

**中(視認性・原因不明のエラー・データ精度)**:
- `core/analysis.py`: Y列にNaNが含まれるとcurve_fitが生の`ValueError`を
  投げていた(他の正規化/Savitzky-Golay等はNaN行を除外済みなのに、
  フィットだけ仲間外れだった)、ガウシアンフィットのY列が丸ごとNaNだと
  `np.nanargmax`が未捕捉クラッシュしていた。両方ともNaN行を事前に除外する
  よう修正(`dataset_mixin.py`のフィット呼び出し元も自動的に恩恵を受ける)。
- `core/analysis.py`の`calculate_peaks`: 「下に凸(谷)」検出は
  `find_peaks(-y_data)`と信号を反転するが、heightのしきい値だけ反転し
  忘れていた(ダイアログのツールチップ自体が「例:-10で谷のみ検出」と
  谷側にも負の値をそのまま使う仕様を明示しており、実際によくある使い方)。
- `gui/main_window.py`: 前回起動時がダークモードだった場合、`apply_theme()`
  が`_create_menu_bar()`まで呼ばれず、それより前に構築されるツールバー等の
  アイコンがライト用の色で焼き込まれ、ダーク背景でほぼ見えなくなっていた。
  アイコン構築前にダークモード設定を反映するよう修正。
- `gui/minimap_widget.py`: `refresh()`のたびに古い`SpanSelector`のイベント
  接続を切断せず作り直しており、操作のたびに際限なくリークしていた
  (1回のドラッグでrange_selectedが重複発火する等の実害)。
- `gui/data_editor.py`: マスク済み行の背景色がライトモード専用の固定色
  (`#DCDCDC`)で、ダークモードでは逆に浮いて見えていた。テーマトークンから
  動的に解決するよう修正。
- `gui/dialogs.py`のHelpDialog/CalcHelpDialog: 非モーダルで開いたまま
  ダークモードを切り替えると、表見出しの色が古いテーマのまま残っていた。
  `refresh_theme()`を新設し`_on_toggle_dark_mode`から呼ぶよう配線。
- `gui/dialogs.py`のResultDialog(フィット結果の残差プロット): 独立した
  Figureのため、ダイアログ本体はダークモードに追従するのに残差プロットだけ
  matplotlib既定の白背景+黒文字のまま浮いていた。

**低(リソースリーク・診断性・プラグインAPI周辺)**:
- `gui/mixins/dataset_mixin.py`のDataEditorDialog、`gui/mixins/help_mixin.py`
  のHelpDialog/CalcHelpDialog: 別のダイアログに切り替える際`close()`のみで
  `deleteLater()`されておらず、開き直すたびにメモリリークしていた。
- `core/plugin_api.py`: プラグイン読み込み失敗時のログが`logger.warning`で
  トレースバックを残していなかった。このtry節はプラグイン自身のコードだけ
  でなくGraphica自身のコード(マニフェスト解析等)も同じexcept節で受けて
  いるため、アプリ側のバグでも「プラグインが壊れている」としか分からず
  切り分けが困難だった。`logger.exception`に変更。
- `core/plugin_testing.py`の`FakeGraphicaPluginAPI`: 実物は
  fit_function/processor/analyzer/panel/plot_type/render_backendの重複登録
  をValueErrorで拒否するが、Fakeは黙って上書きしていた(プラグイン開発者が
  Fakeでの単体テストだけを頼りにすると、重複登録のミスに気づけない)。
  実物と同じ重複チェックを追加。
- `core/safe_eval.py`: `func(**expr)`形式のキーワード引数展開が未捕捉の
  `TypeError`を漏らしていた。明示的に`SafeEvalError`で拒否するよう修正。

### 意図的に修正を見送った(バグ監査で見つかったが今回は対応しない)もの

- `models/project.py`の`_RestrictedUnpickler`許可リストが`numpy`/`pandas`
  パッケージ全体を許可しており、理論上の攻撃面がやや広い(具体的な悪用
  経路は未確認)。またタイムゾーン付き日時列を含む`.pkl`が読み込めない
  可能性がある。セキュリティ境界の変更は誤りのリスクが高いため、今回は
  見送り記録のみ(修正するなら実際に必要な再構築ヘルパーだけを個別に
  許可リスト化する、moderateなコスト)。
- `gui/mixins/quick_access_mixin.py`: プラグインメニューのように2階層以上
  ネストしたメニュー項目は、右クリックでの「クイックアクセスに追加」が
  無反応(サブメニューにコンテキストメニューポリシーが設定されていない)。
  「クイックアクセスの管理...」ダイアログからは同じ操作が可能なため、
  致命度は低いと判断し見送り。
- `gui/mixins/dataset_mixin.py`のデータセット削除がUndoスタックを経由しない
  (Ctrl+Zで戻せない)。同ファイル内の別コメントが「データセットの追加/
  削除/複製は現状Undo非対応」と明記しており、意図的な設計上の割り切りと
  判断(Undo対応するなら`RemoveDatasetCommand`の新設が必要、large相当)。

## 現在のブランチ

`master`(クリーン、push済み、`v1.3.1`タグ付き)。トラック1(PR #1)・
トラック2(PR #2)・トラック3-1(PR #3)・トラック3-2(PR #4, #5, #6, #7,
#8)・トラック3-3(3ブランチ、feature/provenance-tracking等)・トラック3-4
(PR #12=Phase1, PR #13=Phase2+3)は、いずれも既にmasterへマージ・push済み。
使用済みの`git worktree`(・ローカル/リモート両ブランチ)はマージ後に
都度削除済み。v1.3.1(フル解像度エクスポート+バグ修正7件)は`git worktree`
を使わずmaster上で直接作業してコミット済み(トラック3完了後の単発対応
のため)。

`feature/plugin-track4`用の`git worktree`
(リポジトリと同じ階層の `PlotterApp-plugins` フォルダ)はまだ存在する。
**一時停止は2026-09-13に解除済み**(改善ボード D-4、上記「トラック4は再開済み」節
参照)。P-805はmasterへマージしたが、このブランチにはP-101(JCAMP-DX)の
パーサがWIPコミットとして残っているため、**まだ削除しないこと**。

## 直近の完了

**トラック3-1(解析基盤)、10項目全て完了。** 4回に分けてコミット・push済み
(いずれも`feature/analysis-foundation`)。実装の詳細は
`docs/dev/CORE_FEATURES_PROGRESS.md`参照。
- 1回目(コミット`65dd727`): C-401(フィット結果の構造化保持)・C-308(ベースライン
  補正: ALS/多項式/ラバーバンド/手動点)・C-907(データセット表示/非表示トグル、
  ユーザー追加要望により3-1と同時並行で着手、検索・絞り込み部分は未着手)。
- 2回目(コミット`b6bc2af`): C-403(パラメータの初期値・固定・範囲拘束UI)・
  C-311(区間積分)・C-411(ピーク定量表)。
- 3回目(コミット`336d78f`): C-408(モデルライブラリ拡充: Voigt/pseudo-Voigt/
  Lorentzian/2成分指数/Boltzmann/Hill)・C-405(信頼帯・予測帯の描画)・
  C-413(フィット結果の出力・注釈焼込)・C-305(共通X格子へのリサンプリング/補間)。
  C-405は自分の手で実装(core/analysis.pyのcalculate_curve_fit/canvas.pyの
  描画に深く関わるため)、残り3件はバックグラウンドAgent3体を並列展開。
- 4回目(コミット`95dd9da`): C-406(残差プロット)。実装方針(専用ドックパネル
  vs. メインプロット埋め込み型2段パネル)をユーザーに可視化して確認してから
  自分の手で実装。これで3-1の10項目全て完了。

いずれも完了後に差分レビュー→自分でテスト再実行→問題があれば修正、という
手順を踏んでから取り込んでいる。roadmap.htmlの#51〜#60を`true`に更新・
re-publish済み(#150 C-907は表示切替のみのため`false`のまま、タイトルに
注記を追加)。

トラック2 フェーズH-2-3(#42)・H-2-4(#43、実機フィードバックによる
4ラウンドの追加対応込み)・H-2-5(#44、クイックアクセスツールバー)・
H-2-6(#45、ダイアログ群)・H-2-7(#46、プラグイン管理UIへのスタイル適用)・
H-2-8(#47、ステータスバー)・H-3(#48、matplotlib配色連動)・H-4(#49、
アイコンセットの見直し)完了。加えてH-2-6完了後、実機スクリーンショット
提示(ポップアップの既定ボタン・グループ見出しチップが緑のまま/見切れる)
を受けて追加修正(`QPushButton:default`と`QGroupBox::title`を
`selection_accent`/`selection_highlight`に統一、チップのクリッピングは
`top`オフセットを`-6px`→`0px`に変更して解消)。**詳細はこのファイルではなく
`docs/dev/GUI_MODERNIZATION_PROGRESS.md`の該当行(表形式、「H-2-6追加分」行)と
`docs/dev/gui_style_audit.md`の対応する節(Before/After画像付き)を参照すること**
(このファイルは過去の完了履歴を積み上げる場所ではない)。

**H-5実装+バグ監査19件の修正を反映した、文字通りのフルスイート
(カバレッジ計測込み)を実行し、701件全件グリーン(失敗0件)を確認済み
(2026-08-09、実行時間2時間23分)。カバレッジはTOTAL 70%(8450 stmts /
2546 miss、H-5実装のみ・バグ修正前のベースライン66%から改善)。
`docs/dev/roadmap.html`の#50は`true`に更新・再publish済み。

**H-3/H-4で得た重要な発見**: matplotlib純正の`NavigationToolbar2QT`は
アイコン読み込み時にQPalette明度からダークモード配色へ自動的に切り替わる
仕組みを内蔵しているが、これはツールバー構築時(常にライトモード)に
一度だけ実行され、以後ダークモードに切り替えても再読み込みされない
(`_refresh_mpl_toolbar_icons`で対応)。自前のTabler Iconsアイコンも
固定のダークグレー既定色を持っており、H-0調査で「未検証」と記録されていた
ダークモード視認性の懸念が、メインツールバーがほぼ見えなくなるという
実際のバグとして確認された(`_refresh_custom_svg_icons`で対応)。
**「永続的に構築される(ダイアログのように毎回作り直されない)ウィジェットの
アイコン/色は、テーマ切替時に明示的な再読み込みフックが無いと古いテーマの
まま残る」というパターンは、これまでのColorPickerWidget・mathtextプレビュー
と同じ教訓であり、今後も新しいUI要素を追加する際は要注意。**

**H-2-5/H-2-6/H-2-7で得た知見(今後も踏まえること)**: `gui/dialogs.py`の
25ダイアログをバックグラウンドAgent2体で並行監査した結果、22/25は既存の
グローバルQSSを自動継承済みで無問題だった。見つかった3件はいずれも
「QSSが`QListWidgetItem.setBackground()`/`setForeground()`のロールを
無視する」「HTML内に固定色をハードコードしていてダークモード非対応」という、
**QSS自体の調整ではなく個別ウィジェット実装側のバグ**だった
(`ColorPaletteDialog`の色見本が読めない、`HelpDialog`/`CalcHelpDialog`の
表見出しがダークモードで見えない)。さらにH-2-5(クイックアクセスツール
バー)では、`QPushButton`の`:pressed`/`:hover`はH-2-4追加分で青系に統一
済みだったのに**`QToolButton`側の同じ更新が漏れていた**バグを発見(ツール
バー上のボタンは全てQToolButtonのため、この見落としに今まで気づけて
いなかった)。H-2以降の残り項目でも、(1)「QSSトークンの調整だけでなく、
個別ウィジェットが独自にColorRole/HTMLへ色を直接書き込んでいないか」、
(2)「類似ウィジェットクラス(QPushButton/QToolButtonのような)に同じ規約を
適用したはずが、片方だけ漏れていないか」の両方を確認する価値がある。

**教訓(4ラウンド通じて繰り返し得られた重要な知見、今後も踏まえること)**:
- QSS文字列の存在チェックだけのテストでは実際の描画色/レイアウトを検証
  できない(QDockWidgetへの`background`指定は正しかったが、その手前の層
  ―QScrollAreaの中身のwidget、あるいはpixmapサイズがsizeHintを押し広げる
  ―が実際の見た目を決めていた、という「対策した箇所より手前/奥に真因が
  あった」パターンが複数回発生した)。疑わしい箇所には`QWidget.grab()`での
  ピクセル色検証や実際のwidgetサイズ検証を伴う統合テストを追加すること。
- シグナルを`.pressed.emit()`のように手動発火するテストは「配線が正しいか」
  までしか検証できず、Qtの実際のフォーカス遷移タイミングに起因する不具合
  (今回はQPushButtonの既定フォーカスポリシーがマウス押下配送前にフォーカス
  を奪う問題)を見逃す。疑わしい箇所には`QTest.mouseClick()`による実クリック
  再現を伴うテストを追加すること。
- 「幅方向だけ対策して高さ方向を見落とす」「長い/複雑な入力でしか再現しない
  不具合が短い/単純な入力(プレースホルダ等)にも実は残っている」ケースが
  あるため、修正後は両極端な入力(最短/最長、装飾なし/複数装飾の組み合わせ)
  で個別に確認すること。

**H-2-4追加分で実施した変更(1回目)**:
- フォーカス/選択/チェック状態の色をすべて新設`selection_accent`
  (opaqueな青、`#2563EB`/`#3B82F6`)に統一: ボタン/入力欄の`:focus`枠線、
  `QDockWidget[dockActive="true"]`(H-2-3)の枠線、`QTabBar::tab:selected`の
  下線・文字色、`QRadioButton::indicator:checked`、チェックボックスの
  チェック時塗りつぶし。ブランドアクセントとしての`accent`(ボタン背景等)
  自体は変更していない。
- プロパティドックの余計な枠線は`QScrollArea`に一切QSSが無く、Qt既定の
  sunkenフレームがそのまま出ていたのが原因(`QScrollArea { border: none; }`
  で解消)。
- 背景色`bg`/`surface_2`を寒色寄りグレー(`bg=#F6F7F9`, `surface_2=
  #EEF0F3`)に変更(3案提示→ユーザー選択)。
- タイトル/軸ラベル編集を、旧QMenuベースのポップアップパネルから独立
  ポップアップダイアログ`LabelEditDialog`(`gui/dialogs.py`、レイアウト画像
  提示に沿った構成)に置き換え。ギリシャ文字/記号パレット
  (`LABEL_SYMBOL_PALETTE`)もギリシャ文字16種+算術・数学記号16種の計32種に
  拡張。`gui/mixins/settings_mixin.py`/`gui/mixins/ui_setup_mixin.py`の
  旧実装(`_capture_label_format_selection`等)は削除。
- タイトル/軸ラベルのmathtextライブプレビュー(`gui/mathtext_preview.py`、
  日本語グリフフォールバック、`FitWidthPixmapLabel`による幅/高さ自動フィット)、
  クリックで`LabelEditDialog`が開く`_ClickableMathPreviewLabel`、複数装飾の
  合成(`\boldsymbol`)、タブ上部の灰色線・プロットパネル枠線・ミニマップ配色
  等、以降の4ラウンドの詳細は`docs/dev/GUI_MODERNIZATION_PROGRESS.md`の
  「H-2-4追加分」〜「H-2-4追加分(4回目)」行と`docs/dev/gui_style_audit.md`の
  対応節(Before/After画像付き)を参照。

H-2-3で実施した変更:
- `QDockWidget`に枠線+角丸(8px)を追加(`plot_container`と同じ「1枚の
  カード」の考え方)。
- フォーカス時の強調は、QDockWidget自体に「アクティブ」を示すQt標準の状態が
  無いため、新設の`theme.install_dock_focus_highlight(window)`が
  `QApplication.focusChanged`を監視し、フォーカスされたウィジェットの祖先を
  たどってQDockWidgetを特定、動的プロパティ`dockActive`をQSSの属性セレクタ
  (`QDockWidget[dockActive="true"]`)経由で反映する自前実装。**複数タブ対応の
  注意点**: `focusChanged`はプロセス内全体で共有される単一のシグナルのため、
  見つかったドックが管轄する`window`のものでない場合は無視するガードが必須
  (各PlotterAppタブは完全に独立したウィンドウという設計方針)。
  `undo_history_dock`は`MainAppWindow`自身が持つドックのため、
  `gui/main_window.py`側とは別に`gui/main_app_window.py`側でも個別に
  組み込んだ。

H-2-4で実施した変更(実機フィードバックによる複数回の調整):
- スピンボックスの上下ボタンを、独立した角丸ボックス(参考イメージ提示を
  受けて全4隅を丸め、margin付き)に変更し、さらに背景・枠線を常時透明にして
  矢印だけが浮くミニマルな見た目にした。
- 矢印マーク自体の三角形サイズを拡大(`_spinbox_arrow_icon_url()`のキャンバス
  サイズごと見直し、キャッシュファイル名にサイズを含めて旧サイズの使い回しを
  防止)。コンボボックス側の矢印だけ旧サイズ(10px)のまま揃っていなかった
  不具合(実機フィードバックで発覚)も12pxに統一して解消。
- テキスト選択・メニュー/メニューバーの`::item:selected`・コンボボックスの
  ポップアップ・汎用リスト/テーブルの`::item:selected`を、いずれもティール系
  `accent`/`accent_soft`からH-2-2の`selection_highlight`(青)に統一
  (「選択時とかポップアップの色が緑っぽい」との指摘に対応)。ボタンの
  hover/pressedやフォーカス枠は`accent`のまま変更していない。
- `ui_main_window.py`(Designer生成物、手で編集しない方針)に焼き込まれた
  フォームラベルの末尾全角コロン「：」を、`PlotterApp.__init__`最後で
  `_strip_trailing_colon_from_labels()`により実行時に除去した。

H-0の調査で判明した重要な事実(H-2の残り項目でも必ず踏まえること):
- `gui/theme.py`が唯一のQt側QSS/パレット実装(別`.qss`ファイルは無い)。
- **matplotlib側(`gui/canvas.py`)とミニマップ(`gui/minimap_widget.py`)は、
  `gui/theme.py`のトークンとは完全に独立した、それぞれ個別にハードコードされた
  ダーク/ライト配色定数を持つ(値も一致していない)。統合するかは未判断のまま
  スコープ外としている**(docs/dev/gui_style_audit.md 7節参照)。
- 「カスタムカラーパレット」機能(QSettings永続化)はデータセットの線色サイクル
  であり、UIテーマのアクセントカラーとは無関係。

## 次にやること(旧節、内容は古い — 冒頭の「次にやること」節を参照)

**この節は2026-08-17時点で完全に古い(トラック3-2は大型2項目C-003/C-004
含め全て完了済み)。最新の「次に着手すべきこと」は、このファイル冒頭の
「## 次にやること: 未分類項目(トラック3完了後の残りバックログ)への着手」
節を参照すること。この節自体は削除せず残すが、以降のセッションはこの節を
無視してよい。**

- ユーザーが`docs/dev/roadmap.html`の番号(例:「N-M実施」)で作業範囲を指示して
  くるので、その番号**のみ**着手する(スコープ外への自主拡張はしない)。
  着手前に必ず`docs/dev/roadmap.html`の`DATA`配列で該当番号の状態を確認し、
  どのトラック/フェーズかを`docs/dev/Graphica_MASTER_SCHEDULE.md`で確認すること
  (CLAUDE.mdの指示通り)。この運用ルール自体は今も有効。

## 開発の進め方(ユーザーとの合意事項・運用ルール)

- ユーザーは`docs/dev/roadmap.html`(通しナンバリングされたチェックリスト)を見ながら
  「N-M実施」のように番号で作業範囲を指示してくる。指示された番号の項目**のみ**着手し、
  スコープ外への自主的な拡張はしない(CLAUDE.mdの「スコープ規律」節を参照)。
  Track 0の前提条件が終わっていないうちはTrack 1以降に着手しない、という
  ゲート条件もCLAUDE.mdに明記されている。
- **エージェント(Agentツール)は必要に応じて断りなく展開してよい**、
  **pytest実行とgit pushも都度確認を挟まず適宜行ってよい**、とユーザーから明示的に
  許可を得ている。これは通常のセーフティルールより緩和された、このプロジェクト固有の
  運用(セッションの開始時に口頭で合意済み。新セッションでも踏襲してよい)。
- 1項目〜1フェーズの作業がまとまるごとに、次の一連の流れを毎回徹底する:
  1. 実装 + そのテストを書く
  2. **テストの実行範囲は影響範囲に応じて判断する**(2026-08-07にユーザーと
     合意、CLAUDE.mdの「Regression bar」節にも反映済み)。
     - 影響範囲が小さい変更(1コンポーネントのQSS調整、1関数に閉じた変更等):
       変更したテストファイル + 関連する広めの`pytest -k <キーワード>`
       サブセットで十分。
     - 共有状態・グローバル状態・コア機構(`core/`配下、`gui/theme.py`、
       プラグインレジストリのシングルトン、`models/project.py`のシリアライズ等)
       に触れる変更: フルスイート必須(実際にフルスイートでしか再現しない
       不具合が過去2回あった。下記「既知の注意点」参照)。
     - 上記に関わらず、**pushする前には一定の頻度でフルスイートを挟む**
       (毎回である必要はないが、数項目ごと・フェーズの区切りごとには必ず)。
     - フルスイートを実行する場合は500件超・実行に約15〜25分かかるため
       `Bash`の`run_in_background: true`で流し、完了通知を待つ(ポーリングしない)。
  3. 失敗があれば原因を調査して修正する(テスト自体の実行順序依存など、
     実装バグでない場合もあるので切り分ける)
  4. 対象トラックの進捗ファイル(トラック1なら`docs/dev/PLUGIN_API_PROGRESS.md`、
     トラック2なら`docs/dev/GUI_MODERNIZATION_PROGRESS.md`)に完了項目の詳細
     (ID・状態・完了日・実装メモ)を追記
  5. 明確なコミットメッセージでコミット(関連ファイルのみ`git add`、
     autosaveファイルや無関係な変更は含めない)
  6. push
  7. `docs/dev/roadmap.html`の該当番号を`true`に更新し、Artifactとして再publish
  8. **改善ボード(下記)の項目なら、そのdbの`status`を`done`に更新し、
     更新後のボード状況をユーザーに表示する**
  9. **このファイル(`docs/dev/CURRENT_STATE.md`)を最新の状態に上書き**
- **改善ボード(コード監査TODO、2026-09-08〜)での作業指示**:
  ユーザーは`https://claude.ai/code/artifact/947b83ab-3d04-406f-91ca-824ac03d5513`
  (Artifact「Graphica 改善ボード」、全20項目 A/B/C/D/E)の**項目ID**でも作業を
  指示してくる(例:「改善ボードのA-1をやって」)。各項目には根拠(ファイル:行)と
  対応方針が書かれており、**そのまま作業指示として使う**。
  - **着手前**に必ず`read_db`(`action: "read_db"`, `db_op: "list"`,
    `collection: "status"`)で完了済み項目を確認する。docのidが項目ID、
    bodyは`{state: "todo"|"doing"|"done", note, updatedAt}`。
  - **1項目の実装が完了するごとに**`write_db`(`db_op: "set"`,
    `collection: "status"`, `doc_id: <項目ID>`)で`state: "done"`と
    `note`(コミットハッシュ+要約)を書き込み、**更新後のボード進捗を
    ユーザーに表示する**(ユーザーからの明示指示、2026-09-08)。
  - ボードのHTMLソース(`ITEMS`配列)はArtifact側にのみ存在し、リポジトリには
    無い。項目の追加・記述変更が必要な場合は`action: "read"`でHTMLを取得して
    編集・republishする。状態(`status`)はHTMLではなくdb側が正。
- クラッシュ耐性の生命線は「こまめにpushすること」。pushされていない変更は
  会話が失われると一緒に失われるリスクがあるので、大きな作業単位を1つにまとめず、
  区切りが来たらその都度上記フローを回す。
- 複数フェーズ/複数項目を1度に指示された場合、ファイルの重なりが少ない単位に
  分けて並行実装してよい。並行時は担当ファイルの境界を明示的に(自分にも
  Agentにも)言語化してから着手すること。土台となる項目(他の項目が依存する
  変更)は先に自分で片付けてから、独立性の高い残りを並行化するのが安全
  (フェーズFでの実例: F-1のplugin.json必須化を先に完了させてから、
  それに依存するF-2と、独立したF-3/F-4を並行に回した)。
- Agentをバックグラウンドで並行実行させる際、`isolation: "worktree"`は
  このセッションで一度信頼性問題を起こした(下記「既知の注意点」参照)。
  以降は素の(isolationオプション無しの)バックグラウンドAgentを、共有ツリーの
  ファイル境界を極めて具体的に指示した上で使う方針に切り替えており、
  F-3/F-4ではこれで問題なく完了した。

## 既知の注意点

- **★ フルスイートを2本同時に走らせないこと(2026-09-13に実際に事故を起こした)。**
  `scripts/run_tests_chunked.sh`はチャンクファイルを`.ci_test_chunks/`という
  **固定のディレクトリ**に作るため、複数の実行がこれを共有する。片方を
  `TaskStop`等で止めると、その終了処理が`.ci_test_chunks/`を空にし、
  **走り続けているもう片方が参照するチャンクファイルまで道連れになる**。
  そうなるとスクリプトは
  `line 47: .../test_dataset_mixin_chunk_ab: No such file or directory`を出し、
  結果として`python -m pytest -q`(**ファイル引数なしの素のpytest**)を起動して
  しまう。これはCLAUDE.mdが禁じている全件一括実行そのもので、
  **約2時間・メモリ7.6GBまで膨らんで一切完了しなかった**。
  別の実行を始める前に、前の実行が完全に終わっていることを必ず確認する。
  事故った場合は、bash/pythonのプロセスを全て停止 →`.ci_test_chunks/`を削除 →
  クリーンな状態で再実行すること。

- **★ スタック判定にCPU時間の差分「だけ」を使わないこと(同じく2026-09-13)。**
  上記の事故のとき、CPU時間は20秒間で19.9秒増えており(=1コアを100%使用)、
  それだけ見て「健全に計算中」と誤判定した。実際にはログの最終更新が
  **2時間前**で止まっていた。壊れたまま回り続けるケースがあるため、
  **必ず「ログファイルの最終更新からの経過秒数」も併せて見る**こと。
  進捗報告にも含める(例: `LOG_IDLE_SEC=45`)。

- **★ フルスイート実行中の30分ごとの進捗報告は、仕組みで担保すること
  (同じく2026-09-13にユーザーから指摘を受けた)。** CLAUDE.mdに明記されている
  にもかかわらず、バックグラウンドの完了通知を待つだけで途中報告をしていなかった。
  スイート起動と同時に、`sleep 1800`してから進捗スナップショット
  (チャンク数/全体数/パーセント/passed/failed/LOG_IDLE_SEC)を出力する
  バックグラウンドタスクも起動し、それが終了するたびに報告して再セットする。

- **バックグラウンドで実行中のBashタスクが「本当に進行しているか」は、出力ログの
  行数だけでは判断できない**(pytest出力はファイルへリダイレクトされると
  ブロックバッファリングされ、健全に進行中でも数分間ログが1行も増えないことが
  ある)。本当にハングしているかどうかは、PowerShellの`Get-Process -Id <PID>`で
  CPU時間を2回(間に`Start-Sleep`を挟んで)取得し、差分が0かどうかで判定する
  のが確実(差分が0 = 本当にブロックしている、差分が増えている = 健全に計算中)。
  対象PIDは`Get-Process | Where-Object { $_.ProcessName -like "*python*" }`で
  一覧できる。Git Bashの`ps aux`はWindowsネイティブプロセス(python.exe等)を
  正しく列挙しないことがあるため、プロセスの生死確認にはPowerShellを使うこと。
  実際にこの手順で、Qt`QDialog`/`QMessageBox`のモック漏れによる
  ヘッドレス環境での`.exec()`ブロック(CPU使用率0%のまま無限に「実行中」に
  見える)を発見できた実例がある。
- **CIビルドの完了を`gh run list`をポーリングするMonitorスクリプトで監視する際、
  `-R owner/repo`を明示せず`cd`頼みでカレントディレクトリからリポジトリを
  推論させると、`cd`が(パス中の日本語文字等が原因で)効いていない場合に
  `gh`コマンドがエラーになり、`2>/dev/null`でエラーを握りつぶす実装だと
  「進捗ゼロのまま安全上限に到達→スタックと誤判定」という偽陽性を起こす
  (v1.3.2リリース作業で実際に発生: CIは実際には12分で正常完了していたのに、
  Monitorは45分間何も検知できず「スタックの可能性」と報告した)。次回以降は
  `gh run list -R <owner>/<repo> --branch <tag>`のように`-R`を明示し、
  `jq`のパースエラー自体も(空文字列に握りつぶさず)ログに出すこと。
- **バックグラウンドAgentは「フルスイートを実行しない」等の明示的な指示を
  守らないことがある**。作業完了後、上記の方法で放置された長時間ハング
  プロセス(素の`pytest -q`など)がないか確認する習慣が有効。見つかった場合は
  `Stop-Process -Id <PID> -Force`で個別に停止する。

- **ローカルだけでなくCI(GitHub Actions、Windows/macOS両ランナー)でも、
  `pytest`をチャンク分割せず単発実行すると同じ理由(Qt/matplotlibリソースの
  蓄積)でハングする**(2026-08-13に実際に確認: あるコミットのCIランが
  6時間でタイムアウト・強制キャンセルされた)。`.github/workflows/build.yml`
  の両ジョブは、直接`pytest`を呼ぶのをやめて
  `Graphica_project/scripts/run_tests_chunked.sh`(このファイル単位/
  30テストごとの新規プロセス方式をCI向けに切り出したもの)経由に変更済み。
  ローカルで同種の検証をする場合もこのスクリプトを使うこと
  (`bash scripts/run_tests_chunked.sh`、cwdは`Graphica_project/`)。
- **`tests/test_export_preview_panel.py`はpytest自体が全テスト成功を報告した
  後にQt/matplotlibのインタプリタ終了処理でsegfaultすることがある**
  (Windows/macOS両方で再現、テスト内容自体は正しい)。
  `scripts/run_tests_chunked.sh`はpytestの'N passed'サマリー行の有無で
  この既知のクラッシュと本物の失敗を区別しているため、素の`pytest`で
  このファイル単体を回すとrc非0で終わることがあっても慌てないこと。
- `tests/test_gui_style_regression.py`(H-5画像回帰テスト)のベースライン
  PNGはWindows専用。他OSではフォントレンダリングの違いで必ず誤検出するため
  `pytestmark`でWindows限定にしてある。macOS/Linux固有のベースラインを
  別途用意する場合はこの`skipif`を外して対応すること。
- `docs/dev/roadmap.html`は`<title>`+`<style>`+本体HTML+`<script>`のみを持つ
  (`<!DOCTYPE>`/`<html>`/`<head>`/`<body>`タグは書かない)。Artifactツールが
  自動でラップする前提の構造なので、編集時もこの形式を崩さないこと。
- テストスイート全体は実行順序次第でグローバル状態(例: `core/plugin_api.py`の
  `_singleton_api`)が他のテストの影響を受けることがある。新しいテストで
  プロセス全体の共有状態を前提にする場合は、`monkeypatch`で明示的に隔離すること。
  これまでに2回踏んだ実例: `tests/test_source_plugin_field.py`(フェーズC)、
  `tests/test_dialogs.py`の意図的に壊れたプラグインを読み込むテスト(フェーズF、
  「他のテストが先に`_singleton_api`をキャッシュ済みだと、そのテストの
  `load_plugins_once()`呼び出しが何もせず前のキャッシュを返してしまう」という
  同じパターン)。単体では通っても、フルスイートの中で実行順序が変わると
  落ちることがあるため、新しいプラグイン関連テストは必ずフルスイートでの
  再現(または少なくとも`-k plugin`等の広めのサブセットでの実行)まで確認すること。
- 関数のシグネチャを変更した(例: `load_plugins_once()`に`disabled_names`引数を
  追加)際は、その関数を`monkeypatch.setattr`で固定シグネチャの`lambda`に
  差し替えているテストヘルパーが無いか横断的に確認すること。フェーズFで
  `tests/test_quick_access_mixin.py`の`lambda plugins_dir: plugin_api`が
  新しいキーワード引数を受け付けずに壊れた実例がある(`lambda plugins_dir,
  disabled_names=None: plugin_api`に修正して解消)。
- **H-2の「ライト/ダーク両モードでのスクリーンショット記録」完了条件は、実際に
  Qtウィジェットを`QWidget.grab() -> QPixmap.save()`することで満たせる**
  (実機の画面表示やブラウザ系ツールは不要。デスクトップアプリなのでBrowser系
  ツールは使えないことに注意)。`run_startup_checks=False`で`PlotterApp`を作り、
  QSettingsを一時iniにリダイレクト(既存テストの`_make_isolated_plotter_app`と
  同じ手法)した上で、`window.show()`+`processEvents()`を数回回してからgrabすれば、
  実際のレンダリング結果を確認できる。ダークモードは`window.dark_mode_action.
  setChecked(True)`で切り替えてから再度grabする。スクリーンショットは
  `docs/dev/screenshots/h2-N/`配下にPNGで保存し、`docs/dev/gui_style_audit.md`から
  相対パスで埋め込む(実例: H-2-1、`docs/dev/screenshots/h2-1/`)。
- **Agentツールの`isolation: "worktree"`は、このセッションで一度、割り当てられた
  worktreeが理由不明のまま消失する事象が起きた**(`git worktree list`に登録が
  無くなり、パスもENOENT。エージェント自身が削除した形跡は無い)。再現条件は
  不明。発生した場合、エージェントは自力でworktreeの再作成・再アタッチができない
  (pinned cwdのsubagentからの`EnterWorktree`は拒否される)ため、オーケストレーター
  側が「共有ツリーで直接作業してよい」と明示的に許可し、その時点のgit status
  (どのファイルが誰の担当か)を具体的に伝える形で復旧した。並行作業を頼んだ
  Agentから同様の報告(worktree消失・ENOENT)が来た場合は、同じ手順(共有ツリー
  作業の許可+ファイル境界の再提示)で対応すればよい。この間、共有ツリーには
  もう一方の担当者(自分)の未コミット変更が残っているため、`git checkout`/
  `git reset`/`git clean`等の破壊的操作は絶対に指示しないこと。フェーズF以降は
  そもそも`isolation: "worktree"`を使わず、共有ツリー+明示的なファイル境界
  指示のバックグラウンドAgentに統一しており、今のところこちらは安定している。
- **QTreeView/QTreeWidgetのQSSだけでは「アイコン列+テキスト列にまたがる単一の
  角丸選択ハイライト」を実現できない**(H-2-2で判明)。Qt(Fusionスタイル)は
  `CE_ItemViewItem`描画時にデコレーション(アイコン)列とテキスト(display)列を
  別々の矩形として扱い、`::item:selected`の`background`/`border-radius`も
  それぞれ独立に適用するため、2つの矩形の角丸がわずかにズレて隙間ができる。
  QSSの`show-decoration-selected`はPySide6のQTreeView/QTreeWidgetに対応する
  公開APIが無く、指定しても効果が無い。**解決策は`QStyledItemDelegate`を
  サブクラス化し、選択時の背景をQPainterPathで自前描画した上で、
  `option.state`から`State_Selected`を外してから基底実装(`super().paint()`)に
  委譲すること**(実装例: `gui/main_window.py`の`_DatasetTreeSelectionDelegate`)。
- **分岐(展開矢印)用インデント列は`delegate.paint()`とは別経路
  (`QTreeView::drawBranches()`)で描画される**ため、デリゲート側で
  `State_Selected`を外しても、そのフラグ解除の影響を受けない。汎用の
  `::item:selected`スタイルがモデル側の実際の選択状態を見てそのまま
  インデント列に滲み出るため、対象リストに限って`background: transparent`で
  打ち消す必要がある(単に`selection-background-color: transparent`を
  ウィジェットレベルで指定するだけでは不十分だった)。
- **QColor(rgba_css_string)はCSSのrgba()関数記法を解釈できず、不透明の黒に
  無効フォールバックする**(H-2-2で発覚。`"rgba(37, 99, 235, 0.12)"`のような
  QSS埋め込み用トークン文字列をPython側でQColorとして直接使いたい場合、
  `QColor(rgba_css_string)`は`isValid() == False`になり、代わりに不透明な
  黒(0,0,0,255)が返る)。正規表現でr,g,b,aを抽出し、`QColor(r,g,b)`+
  `setAlphaF(a)`で組み立てること(実装例:
  `gui/theme.py`の`current_selection_highlight_qcolor()`)。
- **実機フィードバックでUIの「見た目の意図」を早めに言語化してもらうと手戻りが
  減る**(H-2-2の実例): 「検索ボックスとリストの境界線を消して」という指示を
  「1つの箱に統合する」意味だと誤解して実装し、後から「統合することじゃない、
  それぞれ独立した箱のまま枠線だけ消して」と訂正された。見た目の変更指示が
  複数の解釈を許す場合(特に「境界線を消す」「くっつける」等)は、実装前に
  「独立した箱のまま枠線を消すのか、1つの箱に統合するのか」を確認するか、
  最初の実装を小さく留めて早い段階でスクリーンショットを見せるとよい。
- **`ui_main_window.py`(pyside6-uic生成物)のテキストは`\uXXXX`エスケープ
  形式で埋め込まれている**ため、日本語の語句(例:「凡例名」)や記号
  (例: 全角コロン「：」)をこのファイル内でリテラル文字列として検索しても
  ヒットしない(H-2-4で発覚。`grep`はもちろん、Pythonの`"文字列" in content`
  でも同様に失敗する)。存在確認は`\uXXXX`のコードポイント、またはPySide6を
  実際にimportしてオブジェクトの`.text()`を読む方法で行うこと。
- **QPixmap/QPainterの生成は、QApplicationインスタンスが存在しない状態だと
  不安定(クラッシュしてPythonの例外機構すら通らず、exit code 127で
  トレースバック無しに落ちることがある)**(H-2-4で発覚。同じ`python -c`の
  ワンライナーが、セッション内の別の時点では成功していたにもかかわらず、
  後になって突然この形で落ちるようになった。原因は特定できていないが、
  再現条件は「QApplication未生成のままQPixmap/QPainterを触る」ことに
  一貫して関連している)。`gui/theme.py`の`build_qss()`(内部で矢印アイコンの
  QPixmap/QPainterを生成する)をスクリプトから単体で検証する際は、必ず先に
  `QApplication.instance() or QApplication(sys.argv)`を作ってから呼ぶこと。
  pytest経由(`conftest.py`の`qapp`フィクスチャ)では常にQApplicationが
  用意されているため、この問題は発生しない。
