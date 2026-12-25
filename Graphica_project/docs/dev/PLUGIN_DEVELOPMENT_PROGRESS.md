# トラック4(プラグイン本体の開発) 進捗管理

`Graphica_MASTER_SCHEDULE.md` のトラック4(プラグイン本体の開発)の進捗を記録する。
このファイルは各項目の「どう実装したか」の詳細ログ。**「今どこまで進んでいて次に何を
やるか」の短い要約は`CURRENT_STATE.md`を先に見ること**(新しいセッションはまず
`CURRENT_STATE.md`を読む運用)。このファイルは項目が完了するたびに追記していく
(上書きしない)。トラック1は`PLUGIN_API_PROGRESS.md`、トラック2は
`GUI_MODERNIZATION_PROGRESS.md`、トラック3は`CORE_FEATURES_PROGRESS.md`が
同じ役割を持つ(対象トラックが異なるだけ)。

`docs/dev/Graphica_PLUGIN_BACKLOG.md`の「着手推奨プラグイン Top 8」(P-805→P-101→
P-304→...)の順に着手する。

## ★ 開発の場所: プラグインは種類ごとに別リポジトリ(2026-09-13、ユーザー判断)

**プラグインは本体リポジトリの`plugins/`ではなく、種類ごとに独立した
GitHubリポジトリで開発する。** 命名は`graphica-plugin-<name>`。

本体リポジトリの`plugins/`に残すのは`example_plugin`(APIの使い方を示す
同梱サンプル)だけ。理由は2つ:

- `gui/main_window.py`の`plugin_search_paths()`は`if not is_frozen()`のときだけ
  `resource_path("plugins")`を探索するため、**本体に同梱してもexe利用者には
  届かない**。どのみち配布はzipになる。
- プラグインごとにリリースサイクル・Issue・バージョンを分けられる。

**各プラグインリポジトリの構成**(`graphica-plugin-element-constants`が雛形):

```
<plugin_name>/            ← プラグイン本体(このフォルダ名がプラグイン名になる)
  __init__.py             ← register(api)
  plugin.json             ← name / version / api_version
tests/
  conftest.py             ← QApplicationフィクスチャ + requires_graphica マーカー
scripts/build_zip.py      ← 配布用zipのビルド
README.md / .gitignore / requirements-dev.txt
```

**テストの走らせ方**: リポジトリごとの仮想環境に、PyPI の本体
`pip install "graphica-plot>=2.0,<3"` を入れる(v2.0.0 から PyPI に公開)。本体の
未リリースの変更で試すときだけ `pip install -e <PlotterApp>/Graphica_project`。
プラグインが import するのは `graphica.plugin` / `graphica.plugin.testing` だけ。
本体が無い環境でもデータ処理など本体非依存のテストだけは走るよう、`conftest.py`の
`requires_graphica`マーカーで分岐させる。

**プラグイン同士はimportできない**: `PluginManager._load_module()`が
`graphica_plugin_<name>`という動的モジュール名で読み込むため、
`element_constants.data`のような絶対パスは本番環境では解決しない。
他プラグインのモジュールを再利用したい場合はコピーして同梱すること。

(旧: `feature/plugin-track4`ブランチ+`git worktree`で本体リポジトリ内の
`plugins/`に置く運用。このブランチにはP-101のパーサがWIPで残っているだけ。)

## トラック4: プラグイン開発

| ID | プラグイン | 状態 | 完了日 | 備考 |
|---|---|---|---|---|
| P-805 | 元素・物理定数テーブル | ✅ 完了(別リポジトリ) | 2026-08-15 | `plugins/element_constants/`を新設。データ本体(`data.py`)はGUI/plugin機構いずれにも非依存のプレーンなPythonモジュールとして分離し、「他パックの共通基盤」という位置づけ通り単体テストしやすくした(ただし後述の通り、他プラグインからの直接importでの再利用にはimportlib越しの相対import制約がある)。周期表データ(原子番号/元素記号/英語名/原子量、118元素)はmendeleev/periodictable等の外部パッケージがGraphica同梱パッケージ(numpy/pandas/scipy/matplotlib/PySide6/openpyxl)に含まれておらず追加もできない(プラグインの`requires`規約は同梱パッケージのみ許可)ため自前で同梱、物理定数は`scipy.constants.physical_constants`(CODATA値、同梱済み)をそのまま再利用し値を手で転記していない。UIは現在選択中のデータセットを一切必要としない参照ツールという性質上、`register_analyzer`(Dataset必須)ではなく`register_panel`(項目D-1)で常設ドックパネルとして提供(`ElementConstantsPanel`、検索モード切替+検索欄+結果テーブル)。**実装中に判明した設計上の注意点**: `core/plugin_api.py`の`PluginManager._load_module()`は各プラグインを`graphica_plugin_<name>`という動的モジュール名でimportし、`plugins.<name>`という「本物の」パッケージパスとしては存在しない(ソース実行/PyInstallerフリーズ/ユーザープラグインディレクトリのいずれでも`sys.path`の状態に依存しない安定した参照方法が必要)。そのため同一プラグイン内の他モジュール参照は`from plugins.element_constants.data import ...`のような絶対importではなく、`spec_from_file_location(submodule_search_locations=...)`が提供する相対import(`from .data import ...`)を使う必要がある(最初の実装で絶対importを使い、実際の読み込み経路でのみ失敗する不具合を作りかけたため、`tests/test_element_constants_plugin.py`に`tmp_path`ではなく実際の`plugins/`ディレクトリをそのまま`PluginManager`に渡すスモークテストを追加し、この種の「tmp_pathベースのテストでは検出できない本番経路限定の不具合」を機械的に検出できるようにした)。**2026-09-13、別リポジトリ https://github.com/STsuruga/graphica-plugin-element-constants へ移設**(上記「開発の場所」節のユーザー判断による)。本体リポジトリの`plugins/element_constants/`と`tests/test_element_constants_plugin.py`は削除済み。 |
| P-805 | 元素・同位体・物理定数テーブル v1.2.0 | ✅ リリース | 2026-09-28 | 最初の公開リリース https://github.com/STsuruga/graphica-plugin-element-constants/releases/tag/v1.2.0 。同位体(NIST から生成した 349 核種)・日本語の元素名と定数名での検索・一覧表示・Ctrl+C コピーを追加。LICENSE(MIT)・CLAUDE.md・CI(windows-latest、39 passed)を整備し、PyPI 版と v2.0.0 の exe で実機確認済み。 |
| P-901 | カラースタジオ(グラデーション作成・配色パレット生成)v1.0.0 | ✅ リリース | 2026-09-28 | 最初の公開リリース https://github.com/STsuruga/graphica-plugin-color-studio/releases/tag/v1.0.0 。グラデーションから等間隔に色を抜き出す機能(OKLab ほか4種の補間)と、基準色・画像・RYB/RGB ホイールから配色ルール9種でパレットを作る独立ウィンドウ、ライブラリのドックパネル、登録色・配色パレット・選択中のデータセットへの受け渡し(窓口 ctx のみ使用)。PyPI 版と v2.0.0 の exe で実機確認済み(142 passed)。v2.0.0 の exe に scipy.cluster が同梱されていないため k-means は numpy で自前実装(#77)。窓口の要望は #78。色覚の見え方の切替と警告は実機確認のあとユーザー判断で外した。 |
| P-316 | 質量分析 (MS) パック v1.0.0 | ✅ リリース | 2026-09-29 | 最初の公開リリース https://github.com/STsuruga/graphica-plugin-mass-spec/releases/tag/v1.0.0 。Bruker .d(analysis.baf)をプラグインが直接読む(Bruker のライブラリも ProteoWizard も不要、Windows と macOS。micrOTOF の測定で msconvert と強度は全点一致、m/z は 0.03 ppm 以内。対応していない圧縮方式は msconvert があれば自動変換)。使用許諾の文言(ソフトウェアのリバースエンジニアリングは禁止、データと結果は顧客のもの)を確かめたうえでユーザーの判断で公開。mzML の読み込み、MS ビューア(独立ウィンドウ。測定の一覧と TIC・平均スペクトル・比較の枠の3段、背景の差し引き)、組成式からの同位体パターンと付加イオンの照合(半値全幅で指定)、プロットへの転送、plot type「Stick」。Windows と Mac の実機で確認済み(146 passed)。本体への要望なし。 |
| P-901 | カラースタジオ(グラデーション作成・配色パレット生成)v1.1.0 | ✅ リリース | 2026-10-24 | https://github.com/STsuruga/graphica-plugin-color-studio/releases/tag/v1.1.0 。本体 v2.6.0(プラグイン API 2.2)の新しい画面に合わせた版。「プラグイン」ページ(幅 280px)で欠けていたパネルの下のボタンを2段にし、ウィンドウの設定を graphica.plugin.ui の節・選択肢のボタンに、自前で描く所の色をテーマの色に、済んだ操作を知らせ(トースト)にした。api_version 2.2(本体 2.6.0 以上)。PyPI の 2.6.0 で CI 通過、ライト・ダークの画面をユーザーが確認。 |
| P-316 | 質量分析 (MS) パック v1.1.0 | ✅ リリース | 2026-10-24 | https://github.com/STsuruga/graphica-plugin-mass-spec/releases/tag/v1.1.0 。本体 v2.6.0(プラグイン API 2.2)の新しい画面に合わせた版。中身が空でドックを隠してビューアを開く作りだったパネルを、「プラグイン」ページ(幅 280px)で graphica.plugin.ui の節に「MS ビューアを開く」と、読み込んだ測定の数・選んでいる測定・時間範囲・照合の結果を出す形にした。ビューアのグラフと題名の色を ui.theme_color から読み、明暗の切り替えにも付いてくるように(matplotlib のキャンバスは白いパレットを自分で持つので、パレットから読むとダークでも白かった)。転送は ui.show_toast で知らせる。api_version 2.2(本体 2.6.0 以上)。PyPI の 2.6.0 で CI 通過(150 passed)、ライト・ダークの画面をユーザーが確認。本体への要望なし。 |
| P-116 | データシート(Excel 互換の表計算、範囲からプロット)v1.0.0 | ✅ リリース | 2026-12-24 | 最初の公開リリース https://github.com/STsuruga/graphica-plugin-sheet/releases/tag/v1.0.0 。csv / txt / xlsx などを開き、Excel と同じ書き方の数式・書式・並べ替え・フィルター・連続データを使える表。選んだ範囲をプロットし、シートの値を直すとグラフも変わる。シートは .gra に一緒に保存する。api_version 2.3(本体 2.8.0 以上)。v2.8.1 の exe と PyPI の 2.8.0・2.8.1 で確認済み。macOS は未確認。 |
| P-310 | NMR パック v0.1.0 | ✅ リリース | 2026-12-24 | 最初の公開リリース https://github.com/STsuruga/graphica-plugin-nmr/releases/tag/v0.1.0 。Bruker TopSpin の処理済みの1次元の測定(¹H・¹³C)を開き、位相・ベースライン・化学シフトの補正、積分、ピーク検出をしてグラフに送る(P-107 の読み込みを含む)。補正の値は .gra に保存し、測定フォルダには書き込まない。api_version 2.3(本体 2.8.0 以上)。PyPI の 2.8.1 で CI 通過(73 件)、v2.8.1 の exe で確認済み。ユーザーの手での動作確認はまだ。X 軸の反転をプラグインから切り替える窓口の要望は #175。 |
| P-115 | グラフのデジタイズ(図の画像から数値を読み取る)v1.0.0 | ✅ リリース | 2026-12-24 | 最初の公開リリース https://github.com/STsuruga/graphica-plugin-digitizer/releases/tag/v1.0.0 。図の画像を開く・貼り付け・ドラッグ&ドロップで入れ、軸を較正し(線形・対数・傾いた図)、クリックか、色を指定した自動抽出(線とマーカー)で点を取って、データセットにする。画像・較正・点は .gra に保存する。api_version 2.3(本体 2.8.0 以上)。PyPI の 2.8.1 で CI 通過(101 件)、v2.8.1 の exe(Windows)は自動操作で通し確認済み。macOS は未確認。日付軸とエラーバーは次の版。本体への要望なし。 |
| P-316 | 質量分析 (MS) パック v1.2.0 | ✅ リリース | 2026-12-25 | https://github.com/STsuruga/graphica-plugin-mass-spec/releases/tag/v1.2.0 。計算の点検の M-1〜M-6 を修正(棒のスキャンの平均、0 の点を省いた波形、正負を切り替えた測定、棒/波形の見分け、M+k の名前、付加イオンの書き方)。m/z の並びがそろった波形の値は変わらない。196 passed、本体 2.10.0 でも合格。 |
| P-116 | データシート v1.0.1 | ✅ リリース | 2026-12-25 | https://github.com/STsuruga/graphica-plugin-sheet/releases/tag/v1.0.1 。数式の計算を Excel 16 の値に合わせた(INT・MODE・TEXT・比べ方など。変わる条件はそのリポジトリの CHANGELOG)。865 passed、本体 2.10.0 でも合格。 |
| P-310 | NMR パック v0.1.1 | ✅ リリース | 2026-12-25 | https://github.com/STsuruga/graphica-plugin-nmr/releases/tag/v0.1.1 。保存した後に TopSpin で処理し直した測定で、積分とピークの場所がずれるのを修正。本体 2.10.0 以上では、送ると X 軸の向きもそろう(API 2.4。2.8〜2.9 でも動く)。105 passed。 |
| P-115 | グラフのデジタイズ v1.0.1 | ✅ リリース | 2026-12-25 | https://github.com/STsuruga/graphica-plugin-digitizer/releases/tag/v1.0.1 。目盛りの値「10³」の読み違いと、似た色の線の取り違えを修正。164 passed、本体 2.10.0 でも合格。 |

## 次にやること

**★ 2026-09-17: プラグインは1件ずつ別チャット・別リポジトリで開発する運用を開始(ユーザー判断)。**
2026-09-28、v2.0.0 のリリースに合わせてハブを更新し、「1プラグイン = 1リポジトリ = 1チャット」と、
リポジトリごとの仮想環境に PyPI の graphica-plot を入れる開発環境を明記した。

共通の資料と進捗は **プラグイン開発ハブ(Artifact)** にまとめた:
https://claude.ai/artifact/GZ3LTLJjbxj1LQsAhZFg2o

- 全件の状態は、このファイルではなく**ハブのデータベース**(collection `plugins`、
  doc_id = `P-xxx`、フィールド `state` / `repo` / `version` / `release_url` / `note` /
  `updated`)が正。各プラグインのチャットが着手時・完了時に更新する。
- ハブの各項目に、そのまま新しいチャットへ貼る「引継ぎプロンプト」がある。
- ハブのページ本体は `docs/dev/plugin_hub.html`。仕様や説明を直すときはこのファイルを
  編集して同じ URL に再公開する(状態はデータベース側なので消えない)。
- 共通ルール・API 早見表はハブにある(`docs/plugin_development.md` の誤った例は
  2026-09-17 に修正済み: `Dataset` の必須引数、annotations の形、同梱依存の xlrd、
  `register_render_backend` が未接続であること)。

着手順(ハブの「着手順」と同じ): P-402(統計検定、改善ボード D-3)→ P-101(JCAMP-DX)→
P-304(UV-Vis)→ P-202(スパイク除去)→ P-306(CV)→ P-201(Shirley/Tougaard)→
P-401(PCA)→ P-303(Raman/FT-IR)。

P-101 のパーサ(`plugins/jcamp_dx_importer/parser.py`、221行、未検証)は
`feature/plugin-track4` ブランチの WIP コミット `e6f5a7e` にある。新しいリポジトリへ
移したあと、ブランチと worktree を消すかはユーザー判断。

プラグインが完了したら、ハブの更新に加えて上の表にも1行追記する(本体リポジトリへの
書き込みはこの記録だけ。プラグインのチャットは本体のコードを変更しない)。
