# Graphica プラグイン開発ガイド

このドキュメントは、Graphica本体のソースコードを読まなくても簡単なプラグインを
書けるようにするためのリファレンスです。想定読者はGraphicaのコードベースを
初めて見るサードパーティ開発者です。

> **プラグインは1つにつき1つの独立したリポジトリで開発します。** リポジトリの構成・
> テスト・zip のビルドとリリースの手順は、雛形の
> [graphica-plugin-element-constants](https://github.com/STsuruga/graphica-plugin-element-constants)
> を参照してください。下のクイックスタートの `plugins/` 配置は、ソースから起動した
> Graphica で手早く試すための方法です。

Graphicaのプラグインは、アプリと同じPythonプロセス内で実行される通常のPython
パッケージです。サンドボックスは無いため、**信頼できる配布元のプラグインのみ
導入してください**(自分で書く分には問題ありません)。

---

## クイックスタート

プラグインは `plugins/` フォルダ配下の1サブフォルダとして配置します。最小構成は
次の2ファイルだけです。

```
plugins/
  hello_plugin/
    __init__.py
    plugin.json
```

`plugin.json`(マニフェスト。詳細は後述):

```json
{
  "name": "Hello Plugin",
  "version": "1.0",
  "api_version": "2.0"
}
```

`__init__.py`(トップレベルに `register(api)` 関数を1つ定義するだけ):

```python
def _say_hello(ctx):
    ctx.show_message("Hello from a plugin!")


def register(api):
    api.register_menu_action("Say Hello", _say_hello, shortcut="Ctrl+Shift+H")
```

これだけで、Graphicaを起動すると「プラグイン」メニューに "Say Hello" が追加され、
クリックするとメッセージが表示されます。

プラグインが Graphica とやりとりする相手は2つだけです。

- `register(api)` に渡る **`api`(`GraphicaPluginAPI`)**: 起動時に1回だけ、機能を登録する。
- メニューやパネルに渡る **`ctx`(`PluginContext`)**: 実行時に、そのタブのデータセットを読んだり
  変えたりする窓口。

本体から import してよいのは **`graphica.plugin`**(`Dataset` / `AnalysisResult` / `PluginContext` など)と、
テスト用の **`graphica.plugin.testing`** だけです。Graphica 本体の内部(`core` / `gui` / `models`、
`PlotterApp`、`_` で始まるメソッド)には触らないでください。本体の内部は予告なく変わりますが、
`api`・`ctx`・`graphica.plugin` はプラグイン API の版(`api_version`)で守られています。

---

## プラグインディレクトリと探索の仕組み

Graphicaはプラグインを2箇所から探索します(`gui/main_window.py` の
`plugin_search_paths()`、項目E-1):

1. **ソースから `python main.py` で実行している場合のみ**:
   `Graphica_project/plugins/`(このリポジトリの `plugins/` フォルダ。開発者向け)
2. **常に**: `%LOCALAPPDATA%\Graphica\plugins`
   (`core/app_paths.py` の `get_user_plugins_dir()`。exe配布版でも書き込み可能な
   ユーザー専用フォルダ)

exe化されたビルド(`is_frozen()` が真、つまり `sys._MEIPASS` が存在する状態)
では1.は探索されません。exeを配布されたユーザーが自分でプラグインを追加する
場合は、必ず2.の `%LOCALAPPDATA%\Graphica\plugins` フォルダにプラグインの
サブフォルダを配置してもらうことになります。

同名のプラグインフォルダが両方の探索パスに存在する場合、探索順の早い方
(開発時なら1.)が採用され、もう一方は警告ログを出してスキップされます。

各サブフォルダの直下には `__init__.py` と `plugin.json` が必須です。
`__init__.py` が存在しないフォルダはそもそもプラグイン候補として認識されません。

### エンドユーザー向け: zipインストール

左の帯の「プラグイン」のページの「追加 ▸ zip ファイルを選ぶ...」か、環境設定ダイアログの「プラグイン」タブの
「プラグインをインストール...」ボタンから、プラグインをzip
ファイルとしてインストールできます(`core/plugin_install.py`、項目E-2)。
zipは以下のいずれかのレイアウトに対応しています。

- (a) 単一のトップレベルフォルダの中に `__init__.py` がある
  (例: `my_plugin/__init__.py`)
- (b) `__init__.py` がzipルート直下にある(フォルダに包まれていない)

インストール先は常に `%LOCALAPPDATA%\Graphica\plugins` で、同名プラグインの
再インストール(上書き)にも対応しています。

プラグイン開発者としては、配布用に上記(a)または(b)のレイアウトでzip化して
おけば、この導線でそのままユーザーに配ってもらえます。

### プラグインの更新(公開プラグインの一覧)

Graphica は起動時(1日1回)と **ヘルプ ▸ プラグインの更新を確認...**(左の「プラグイン」のページと、環境設定の
「プラグイン」タブの「更新を確認...」も同じ)で、ユーザーのプラグインフォルダに入っているプラグインに新しい版が出ていないかを調べ、
見つかれば一覧で知らせます。ユーザーが選んだものだけを、ダウンロードして大きさと SHA-256 を確かめ、
入れ替えます(反映は次の起動から)。調べるのは次の2つで、どちらも匿名の GET です。

- **公開プラグインの一覧** `Graphica_project/docs/plugin_index.json`(本体リポジトリの master)。
  `{"folder": インストール先のフォルダ名, "name": plugin.json の name, "repo": "owner/リポジトリ"}` の並び。
  入れたプラグインとはフォルダ名で、無ければ名前で突き合わせます。
- そのリポジトリの **GitHub の最新リリース**。タグ(`v1.2.0` など、先頭の v は除く)を版として
  `plugin.json` の `version` と比べ、添付の最初の `.zip` を使います。

更新の対象になるには、次を守ってください。

- 最初のリリースのときに、一覧に1行足す(本体リポジトリへの書き込みは、この行と進捗表の1行と Wiki の一覧だけ)。
  紹介ページができたら、本体の `core/plugin_updates.py` の `PUBLISHED_PLUGIN_PAGES` にも同じ顔ぶれを足します
  (そろっていないとテストが落ちます)。
- リリースのタグと `plugin.json` の `version` をそろえ、zip を添付する。
- zip は (a) のレイアウト(トップのフォルダ名がインストール先のフォルダ名)にする。フォルダ名を変えると別の
  プラグインとして扱われます。
- 新しい版の `api_version` がユーザーの Graphica で使えないときは入れ替えません(「Graphica を更新してから」と出ます)。

---

## `plugin.json`(マニフェスト)

各プラグインフォルダの直下に `plugin.json` を置く必要があります
(`core/plugin_manifest.py`、項目F-1)。**必須キーは `name` / `version` /
`api_version` の3つだけ**です。

```json
{
  "name": "JCAMP Importer",
  "version": "1.0",
  "api_version": "2.0",
  "author": "Your Name",
  "description": "JCAMP-DX file import support",
  "display_name": {"ja": "JCAMP の読み込み", "en": "JCAMP Importer"},
  "icon": "icon.png",
  "homepage": "https://example.org/jcamp-importer",
  "requires": ["numpy"],
  "entry_point": "graphica_plugin_jcamp:register"
}
```

- `name` (必須): プラグインの表示名。
- `version` (必須): プラグイン自身のバージョン文字列(任意の書式。Graphica側は
  中身を検証しません)。
- `api_version` (必須): このプラグインが対応するGraphicaプラグインAPIの
  バージョン。現在の値は **`"2.4"`**(`core/plugin_manifest.py` の
  `PLUGIN_API_VERSION`)。ここが一致しないプラグインは、`__init__.py` を
  importすることすら無く、ロード前に安全にスキップされます。
  **主番号が本体と同じで、小番号が本体以下なら読み込まれます**(下の「版の方針」)。
  `"1.0"` のプラグインは 2.0 では読み込まれません(移行方法は末尾の「1.0 からの移行」)。
- `author` (任意、推奨): 環境設定の「プラグイン」タブに出ます。
- `description` (任意、推奨): 左の帯の「プラグイン」のページで、名前の下に出ます(1行。続きは「…」で省き、全文はツールチップ)。
  何ができるプラグインかを、利用者向けに短い1文で書いてください。末尾の `(P-数字)` は出しません。
- `display_name` (任意): 「プラグイン」のページに出す名前。`{"ja": ..., "en": ...}` で言語ごとに書きます(片方だけでも可)。
  無いときは、日本語の画面では最初のパネルの名前、パネルが無ければ最初のメニュー項目の文字(末尾の「...」は除く)、
  英語の画面では `name` を出します。`name` は更新の突き合わせにも使うので、途中で変えないでください。
- `icon` (任意): 「プラグイン」のページの行に出す絵。プラグインのフォルダからの相対パスで、**フォルダの中の
  PNG か JPEG だけ**です(`..` や絶対パス、SVG は使えません)。28px で出るので、128×128 くらいの正方形で、
  明るい背景でも暗い背景でも見えるものにしてください。1 MB か 2048px を超えるもの・読めないものは使わず、
  共通のパズルの絵を出します(プラグインの読み込みは失敗しません)。
- `homepage` (任意): 行の右クリックの「紹介ページを開く」で開くページ。`https://` だけです。公開プラグインの一覧に
  あるものは、書かなくても公式サイトの紹介ページを開きます。
- 上の5つは表示だけに使い、無くても読み込みは失敗しません。`display_name`・`icon`・`homepage` を知らない古い版の Graphica は
  無視するだけなので、足しても `api_version` を上げる必要はありません。
- `requires` (任意): 依存ポリシー節を参照。
- `entry_point` (任意、**現時点では未使用**): 将来の拡張用に予約されている
  フィールドです。今は何を書いても実際の挙動には影響しません。ロード処理は
  常に「プラグインフォルダ直下の `__init__.py` にある `register(api)` 関数を
  呼ぶ」という固定の規約で動いており、`entry_point` の値を見て別のモジュールや
  関数を探すような実装にはまだなっていません。書いても無視されるだけなので、
  将来の互換性のために書いておいて構いませんが、「これで呼び出し先を変えられる」
  と誤解しないでください。

`plugin.json` が無い、JSONとして壊れている、JSONオブジェクトでない、必須キーが
欠けている、`api_version` が不一致——これらはいずれも例外を起こさず、該当
プラグインだけが警告ログとともにスキップされます(他のプラグインの読み込みや
アプリ本体の起動には影響しません)。

### 版の方針

プラグイン API の版は `主番号.小番号` です。

- **小番号が上がる**(2.0 → 2.1): 窓口のメソッドやフックが**増えた**だけ。今あるプラグインはそのまま動きます。
  新しい機能を使うプラグインは、`api_version` をその版(`"2.1"`)にします。古い本体(2.0)では読み込まれません。
- **主番号が上がる**(2.x → 3.0): 何かが**消えた・変わった**。この資料に移行表を書きます。
  古い主番号のプラグインは読み込まれないので、`api_version` を上げて書き直します。

`api_version` には、プラグインが使う機能がそろった最も古い版を書くと、いちばん多くの本体で動きます。

| 版 | 増えたもの |
|---|---|
| 2.4 | X 軸の向き `ctx.set_x_axis_inverted(inverted, subplot=0)` |
| 2.3 | プロジェクトに保存するデータ `ctx.project_data()`・`ctx.set_project_data(data)`、通知 `ctx.on_project_saving(callback)`・`ctx.on_project_loaded(callback)`(「プロジェクトにデータを保存する」) |
| 2.2 | パネルの部品 `graphica.plugin.ui`(節・スイッチ・選択肢のボタン・テーマの色・知らせ。「プラグイン製パネルのスタイルガイド」) |
| 2.1 | `ctx.undo_group(description)`、`ctx.set_active_color_palette(name)` |
| 2.0 | 窓口 `PluginContext`(「1.0 からの移行」) |

---

## 依存パッケージポリシー

プラグインが `import` できるのは、**標準ライブラリ**と、**Graphica本体が既に
同梱している依存パッケージ**だけです(`requirements.txt` より):

- `PySide6`
- `matplotlib`
- `numpy`
- `pandas`
- `scipy`
- `openpyxl`
- `xlrd`

**exe/app 配布版の `scipy` は、本体が使うサブパッケージと `scipy.cluster` だけです**
(`cluster`・`constants`・`fft`・`integrate`・`interpolate`・`linalg`・`ndimage`・`optimize`・
`signal`・`sparse`・`spatial`・`special`・`stats`)。プラグインのテストは pip 版で動くので、
それ以外(`scipy.io` など)を使うと、テストは通っても exe でだけ `ModuleNotFoundError` に
なります。使うサブパッケージは `requires` に書いておくと(例: `["scipy.io"]`)、無い環境では
読み込まずにスキップされます。必要なものは Issue で同梱を依頼してください。

これ以外の外部パッケージ(例: `requests`)への依存は避けてください。exe配布版
にはこれらしか同梱されておらず、プラグインが独自に追加パッケージを
`pip install` させることは想定していません(pip版のGraphicaであれば、
ユーザー自身がその環境に追加パッケージを入れれば動作させられます)。

`plugin.json` の任意キー `"requires"` に、そのプラグインが必要とする
importできるモジュール名のリストを書いておくと、Graphica起動時に
`importlib.util.find_spec()` で存在確認が行われます(`core/plugin_api.py` の
`_check_plugin_dependencies`)。1つでも見つからないモジュールがあれば、
そのプラグイン全体が「依存パッケージが不足しています」という明確なメッセージ
とともにスキップされます(クラッシュはしません)。

```json
{
  "name": "SciPy Fitter",
  "version": "1.0",
  "api_version": "2.0",
  "requires": ["scipy"]
}
```

---

## 「プラグイン」のページでの見え方

左の帯の「プラグイン」のページには、入れているプラグインが1行ずつ並びます。プラグイン側で何かを書く必要はなく、
`register()` で登録したものから決まります。

- **「開く」**: 最初に登録したメニュー項目を実行します。いちばん使う画面を開く項目を、最初に登録してください。
- メニュー項目が無くパネルがあれば「表示」になり、最初のパネルを開きます。
- 登録したものは、行の「…」と右クリックのメニューから全部使えます。
- プロットの種類・読み込み・書き出し・フィットの関数だけのプラグインは、ボタンの代わりに、増えたものを出します。
- 無効にしたもの・読み込めなかったものも、理由と一緒に下に並びます。

---

## `register_*` フック一覧

以下すべて、`register(api)` の中で `api.register_xxx(...)` として呼び出します。
**どのフックも呼び出し自体は例外を送出しません** — 登録に失敗した場合は
戻り値が `False` になり、失敗の詳細はログとプラグイン管理UI側に記録される
だけです(詳しくは「エラー処理と診断」の節を参照)。戻り値が要らなければ
無視して構いません。

### `register_fit_function(name, func, param_names, p0=None)`

カーブフィットの選択肢に、プラグイン提供の関数を追加します。

- `name` (str): フィットタイプのコンボボックスに表示される名前。組み込みの
  フィットタイプ名や他のプラグインの登録名と重複できません。
- `func` (callable): `scipy.optimize.curve_fit` にそのまま渡せる
  `f(x, *params)` 形式の関数。
- `param_names` (list[str]): パラメータ名のリスト(結果表示に使われます)。
- `p0` (list[float] | callable | None): 初期値のリスト、または
  `(x_data, y_data) -> list[float]` を返す関数。省略時は全パラメータが `1.0`
  として初期化されます。

```python
import numpy as np

def double_exp(x, a, b, c, d):
    return a * np.exp(-b * x) + c * np.exp(-d * x)

def double_exp_p0(x_data, y_data):
    amp = float(np.nanmax(np.abs(y_data))) or 1.0
    return [amp, 1.0, amp, 0.1]

def register(api):
    api.register_fit_function(
        "Double Exponential Decay", double_exp, ["a", "b", "c", "d"], p0=double_exp_p0
    )
```

登録すると、カーブフィットのフィットタイプ選択コンボボックスに `name` の値が
追加され、ユーザーが選択すると `func`/`param_names`/`p0` を使ったフィットが
実行されます。

### `register_menu_action(text, callback, shortcut=None)`

「プラグイン」メニューにアクションを追加します。

- `text` (str): メニューに表示するテキスト。
- `callback` (callable): `(ctx) -> None`。選んだときのタブの窓口(`PluginContext`)が渡ります。
  例外を出すと、プラグイン名付きのエラーとして表示されます(アプリは止まりません)。
- `shortcut` (str | None): キーボードショートカット(例: `"Ctrl+Shift+P"`)。

```python
def _show_name(ctx):
    ds = ctx.current_dataset()
    if ds is None:
        ctx.show_message("データセットを選んでください。")
        return
    ctx.show_message(ds.name)

def register(api):
    api.register_menu_action("Show current dataset name", _show_name, shortcut="Ctrl+Alt+N")
```

> Graphica は複数のタブを開けます。`ctx` はそのつど、選んだときのタブのものが渡ります。
> 前に受け取った `ctx` を保存して別のときに使うと、別のタブを操作してしまうので避けてください。

### `register_importer(extensions, loader, *, name=None, priority=0)`

データファイルの読み込みに、プラグイン提供のローダーを追加します。登録した
拡張子は、データ追加のファイルダイアログとドラッグ&ドロップ一括取込の両方で
自動的に受け付けられるようになります。

- `extensions` (list[str]): 対応する拡張子のリスト(例: `[".jdx", ".dx"]`。
  先頭のピリオドは省略可、大文字小文字も区別されません)。
- `loader` (callable): ファイルパス(str)を受け取り、`pandas.DataFrame` を
  返す関数。
- `name` (str | None): エラーメッセージ等に表示する名前。省略時は登録元
  プラグイン名が使われます。
- `priority` (int): 同じ拡張子に複数のプラグインが登録した場合の優先順位
  (値が大きいほど優先。同点の場合は登録順)。

現時点では**単一の `pandas.DataFrame` を返すローダーのみ**サポートされます
(複数シート/複数データセットを一度に返す形式は未対応です)。

```python
import pandas as pd

def load_jdx(filepath):
    # 実際にはここでJCAMP-DXパーサ等を呼ぶ
    return pd.DataFrame({"x": [...], "y": [...]})

def register(api):
    api.register_importer([".jdx", ".dx"], load_jdx, name="JCAMP Importer", priority=10)
```

### `register_exporter(format_name, extension, writer, *, name=None)`

プロットのエクスポート形式に、プラグイン提供の書き出し処理を追加します。
バッチエクスポートの「形式」コンボボックスと、単発エクスポートの保存ダイアログ
の両方から選べるようになります。

- `format_name` (str): エクスポート形式の選択肢に表示される名前(例:
  `"MyFormat"`)。バッチエクスポートダイアログの形式コンボの選択値としてそのまま
  使われます。
- `extension` (str): 出力ファイルの拡張子(先頭ピリオドは省略可)。
- `writer` (callable): `(matplotlib.figure.Figure, 出力パス: str)` を受け取り、
  ファイルへの書き出しを行う関数。戻り値は使われません。
- `name` (str | None): エラーメッセージ等に表示する名前。省略時は登録元
  プラグイン名。

```python
def write_myformat(fig, out_path):
    fig.savefig(out_path)  # 実際には独自形式の書き出し処理

def register(api):
    api.register_exporter("MyFormat", ".myf", write_myformat)
```

### `register_processor(name, fn, *, category="general", param_schema=None)`

「現在のデータセット」に対する**非破壊の**データ処理を、プラグインメニューの
「データ処理」配下に追加します。

- `name` (str): メニューに表示される名前。他のプラグインの同名処理と重複
  できません。
- `fn` (callable): `(Dataset, dict) -> Dataset`。第2引数は `param_schema` から
  自動生成されたフォームで入力された値の辞書(`param_schema` 省略時は空の辞書)。
- `category` (str): メニューでのグルーピングに使うカテゴリ名。
- `param_schema` (list[dict] | None): パラメータ入力フォームの自動生成に使う
  スキーマ。書式は後述。省略時はパラメータ入力なしで即実行されます。

**`fn` は元の `Dataset` を一切変更せず、新しい `Dataset` を返してください。**
実行結果の新規Datasetの追加はGraphica側でUndo/Redoスタックにpushされるため、
プラグイン側はUndoを一切意識する必要がありません(詳しくは「プラグイン作者
向けの設計原則」の節を参照)。

```python
import numpy as np
from graphica.plugin import Dataset

def smooth(dataset, params):
    window = params["window"]
    new_df = dataset.df.copy()
    new_df["y"] = new_df["y"].rolling(window, center=True, min_periods=1).mean()
    return Dataset(name=f"{dataset.name} (smoothed)", df=new_df,
                   x_col_name=dataset.x_col_name, y_col_name="y", color=dataset.color)

def register(api):
    api.register_processor(
        "Moving Average",
        smooth,
        category="Smoothing",
        param_schema=[
            {"name": "window", "label": "Window size", "type": "int",
             "default": 5, "min": 1, "max": 999},
        ],
    )
```

### `register_analyzer(name, fn, *, output_kind="table", param_schema=None)`

「現在のデータセット」を解析し、**構造化された結果**(表・注釈・派生データセット)
を返すフックを、プラグインメニューの「解析」配下に追加します。

- `name` (str): メニューに表示される名前。他のプラグインの同名解析と重複
  できません。
- `fn` (callable): `(Dataset, dict) -> AnalysisResult`。第2引数は
  `register_processor` と同様、`param_schema` から自動生成されたフォームの
  入力値。
- `output_kind` (str): 解析結果の主な性質を表す分類用の文字列。現状は表示上の
  分類用途のみで、動作は変わりません(例: `"table"`)。
- `param_schema` (list[dict] | None): `register_processor` と同じ形式。

`fn` の戻り値は `core/plugin_types.py` の `AnalysisResult`(dataclass)です。

```python
@dataclass
class AnalysisResult:
    table: object = None             # pandas.DataFrame | None
    annotations: list | None = None  # list[dict] | None
    new_datasets: list | None = None # list[Dataset] | None
```

- `table`: `pandas.DataFrame`。結果ダイアログに表として表示され、CSV出力も
  できます。
- `annotations`: 現在の軸に注釈として追加される辞書のリスト(Undo対応)。
  使える形は `type` ごとに次のとおりです(座標はデータ座標。`stat` だけ軸の相対座標 0〜1)。
  - テキスト: `{"type": "text", "xy": [x, y], "text": "...", "color": "#000000"}`
  - 矢印: `{"type": "arrow", "xy": [x, y], "xytext": [x, y], "text": "...", "arrow_style": "single" | "double" | "bracket", "arrow_curvature": 0.0}`
  - 範囲の強調: `{"type": "vspan" | "hspan", "range": [lo, hi], "color": "...", "alpha": 0.2}`
  - 統計値ラベル: `{"type": "stat", "dataset_id": "...", "stat": "mean" | "std" | "max" | "min" | "r_squared", "xy": [0.05, 0.95]}`
- `new_datasets`: 非破壊に(Undo対応で)追加される新規 `Dataset` のリスト。

3つとも省略可能(`None`)で、必要なものだけ埋めれば構いません。3つ全部を
使う例:

```python
import pandas as pd
from graphica.plugin import AnalysisResult, Dataset

def find_peak(dataset, params):
    x, y = dataset.x_data, dataset.y_data
    idx = y.argmax()
    peak_table = pd.DataFrame({"x": [x[idx]], "y": [y[idx]]})
    annotation = {"type": "text", "xy": [float(x[idx]), float(y[idx])], "text": "peak"}
    baseline = Dataset(name=f"{dataset.name} (baseline)", df=dataset.df.assign(**{dataset.y_col_name: 0}),
                       x_col_name=dataset.x_col_name, y_col_name=dataset.y_col_name, color=dataset.color)
    return AnalysisResult(
        table=peak_table,
        annotations=[annotation],
        new_datasets=[baseline],
    )

def register(api):
    api.register_analyzer("Peak Finder", find_peak, output_kind="table")
```

#### `param_schema` の書式(`register_processor`/`register_analyzer` 共通)

`param_schema` は辞書のリストで、各要素はパラメータ入力フォームの1行に対応
します(自動生成は `gui/dialogs/app.py` の `PluginParamDialog` が行います)。各要素
のキー:

| キー | 必須 | 説明 |
|---|---|---|
| `name` | 必須 | パラメータ名。`fn` の第2引数の辞書のキーになる |
| `label` | 任意 | フォームに表示するラベル(省略時は `name`) |
| `type` | 任意(省略時 `"str"`) | `"int"` / `"float"` / `"str"` / `"bool"` / `"choice"` |
| `default` | 任意 | 初期値 |
| `min` / `max` | `int`/`float`のみ | 値の範囲 |
| `choices` | `choice`のみ | 選択肢のリスト |
| `decimals` | `float`のみ | 小数点以下桁数(省略時4) |

```python
param_schema = [
    {"name": "window", "label": "Window size", "type": "int", "default": 5, "min": 1, "max": 999},
    {"name": "threshold", "label": "Threshold", "type": "float", "default": 0.1, "decimals": 3},
    {"name": "mode", "label": "Mode", "type": "choice", "default": "linear", "choices": ["linear", "log"]},
    {"name": "normalize", "label": "Normalize", "type": "bool", "default": True},
]
```

### `register_panel(name, widget_factory, *, area="right")`

プラグイン製のパネルを追加します。パネルは画面の左端の帯の「プラグイン」のページの中に開き、上の矢印か
帯の「プラグイン」を押すと、一覧に戻ります(帯を押したときは、いつも一覧から始まります)。一覧に戻っても、ほかのページへ行っても、パネルの部品はそのまま残ります。

- `name` (str): パネルの名前(パネルの見出し、一覧の「…」のメニュー、「プラグイン ▸ パネル」メニューに使われる)。
  他のプラグインの同名パネルと重複できません。
- `widget_factory` (callable): `(ctx) -> QWidget`。そのタブの窓口(`PluginContext`)が渡ります。
  パネルはこの `ctx` を持ち続けてかまいません(パネルはタブと一緒に作られ、一緒に消えます)。
- `area` (str): `"right"` / `"left"` / `"top"` / `"bottom"` のいずれか。今は置き場所の希望として受け取るだけで、
  どの値でも「プラグイン」のページに入ります(呼び方は変わらないので、プラグイン側の変更は要りません)。
  ページの幅は 280px なので、横に広い部品は縦に並べるか、スクロールできるようにしてください。

```python
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel

class MyPanel(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self._ctx = ctx
        self._label = QLabel()
        QVBoxLayout(self).addWidget(self._label)
        ctx.on_datasets_changed(self._refresh)                # データセットが変わったら
        ctx.on_selection_changed(lambda ds: self._refresh())  # 選択が変わったら
        self._refresh()

    def _refresh(self):
        ds = self._ctx.current_dataset()
        name = ds.name if ds else "-"
        self._label.setText(f"{len(self._ctx.datasets())} 件 / 選択: {name}")

def register(api):
    api.register_panel("My Panel", MyPanel, area="right")
```

**重要な実行時の挙動**(`gui/main_window.py` を確認):

- `widget_factory` は**タブ(`PlotterApp` インスタンス)ごとに、タブの構築時に
  個別に1回だけ**呼ばれます。開いているタブが3つあれば `widget_factory` は
  3回呼ばれ、それぞれ独立した `QWidget` インスタンスが3つ作られます。
- `widget_factory` は**実際の `QWidget` サブクラスのインスタンスを返す必要が
  あります**。`QWidget` でない値を返した場合、または呼び出し中に例外が
  発生した場合は、そのタブでのみパネルの構築がスキップされます(警告ログに
  記録されるだけで、他のパネル・そのタブ自体の起動・他のタブへは影響しません)。
  つまり1タブでの構築失敗が、アプリ全体やそのタブの起動を止めることは
  ありません。
- 作れなかったパネルは、「プラグイン」のページのそのプラグインの行に理由が出ます。
- パネルは、利用者が開くまで見えません(前の起動で開いていたパネルを自動で開き直すこともありません)。

### `register_plot_type(type_name, drawer, *, requires_2d=False)`

データセットのプロット種別(`plot_type`)に、プラグイン提供の描画方法を
追加します。組み込みの種別(`'Line'` / `'Scatter'` / `'Line+Scatter'` / `'Area'` /
`'Bar'` / `'Step'` / `'Density Scatter'` / `'Z-Color Scatter'`)の描画コードは変更されず、
未知の `plot_type` に遭遇した場合のフォールバック経路として動作します。

- `type_name` (str): `ds.plot_type` に設定される値。データセットプロパティ
  ダイアログのプロット種別コンボボックスにも表示されます(組み込みの種別・他の
  プラグインの同名と重複できません)。
- `drawer` (callable): `(Dataset, Axes, x_data, y_data) -> Artist | None`。
  `x_data`/`y_data` は、既にウォーターフォールのオフセット等が適用済みの
  「描画用配列」です(`ds.x_data`/`ds.y_data` そのものとは限りません)。
  戻り値の `Artist` は `ds.artist` にキャッシュされ、凡例表示に使われます
  (不要なら `None` を返して構いません)。
- `requires_2d` (bool): 現状は表示上の分類用途のみ(将来の2Dマップ系プラグイン
  向けの予約フラグ)。

```python
def draw_step(dataset, ax, x_data, y_data):
    (artist,) = ax.step(x_data, y_data, where="mid", color=dataset.color, label=dataset.name)
    return artist

def register(api):
    api.register_plot_type("Step", draw_step)
```

**既知の制限**: ウォーターフォールの隠蔽描画・グラデーション等、組み込み
プロット種別に対する追加オーバーレイ機能は、プラグイン製 `plot_type` には
**自動適用されません**(`gui/canvas.py` の `_draw_data` は未知の `plot_type` を
見つけると、このレジストリを引いて `drawer` をそのまま呼ぶだけの独立した経路
です)。それらの見た目が必要な場合は `drawer` の中で自前に実装してください。

### `register_render_backend(name, backend)`

将来のLaTeX(`usetex`)レンダリング差し替え用に予約されたフックです。**現時点では登録が
記録されるだけで、描画には一切接続されていません**(`backend` の契約も未定義)。
このフックに依存するプラグイン(P-601など)は、本体側の接続作業が先に必要です。

---

## 窓口 `PluginContext`(`ctx`)

メニューの `callback` とパネルの `widget_factory` に渡る、タブ1つ・プラグイン1つごとの窓口です
(仕様は `core/plugin_context.py`)。データセットを変える操作はすべて **Undo で取り消せます**。

| メソッド | 内容 |
|---|---|
| `datasets()` | タブの全データセット(リストはコピー。要素は本体と同じ `Dataset`) |
| `current_dataset()` | データセット一覧で選ばれているもの(無ければ `None`) |
| `selected_datasets()` | 選択中のもの(複数選択を含む) |
| `add_dataset(dataset, description=None)` | データセットを追加(Undo 可) |
| `set_dataset_properties(dataset, values, description=None)` | 属性をまとめて変更して再描画(Undo 可)。例: `{"color": "#1f77b4", "linewidth": 2.0}`。`Dataset` に無い属性名は `AttributeError` |
| `undo_group(description)` | `with ctx.undo_group("配色を適用"):` の中で行った `add_dataset` / `set_dataset_properties` / `set_x_axis_inverted` を Undo 1回分にまとめる(2.1)。何も変えなければ積まない。入れ子は外側にまとまる。中で足したデータセットのグラフの描き直しは、抜けるとき(と、その Undo / Redo のとき)の1回にまとまる |
| `set_x_axis_inverted(inverted, subplot=0, description=None)` | X 軸を右ほど小さい向き(`True`)か大きい向き(`False`)にする(2.4、Undo 可)。すでにその向きなら何もしない。X 軸を共有しているときは、全部のサブプロットの向きが変わる。無いサブプロットは `ValueError`。化学シフトや波数のデータを足すときは、`undo_group` の中で `add_dataset` と一緒に呼ぶ |
| `redraw()` | グラフを描き直す |
| `on_datasets_changed(callback)` | 追加・削除・変更・読み込みのあとに `callback()`。描き直しのたびに呼ばれるので軽くする |
| `on_selection_changed(callback)` | 選択が変わったら `callback(current_dataset)` |
| `project_data()` / `set_project_data(data)` | プロジェクトファイル(.gra)に入れる、このプラグインのデータ(2.3)。下の「プロジェクトにデータを保存する」 |
| `on_project_saving(callback)` | 保存・オートセーブ・未保存の変更の確認の直前に `callback()`(2.3) |
| `on_project_loaded(callback)` | プロジェクトを開いて中身が入れ替わったら `callback()`(2.3) |
| `parent_widget` | ダイアログの親にするウィンドウ |
| `show_message(text, title=None)` / `show_error(text, title=None)` | メッセージ表示(タイトルの既定はプラグイン名) |
| `data_dir` | このプラグイン専用の書き込み用フォルダ(`%LOCALAPPDATA%\Graphica\plugin_data\<名前>`)。設定やライブラリはここに保存する |
| `named_colors()` / `set_named_colors(entries)` | 本体の「名前付きの色」(`[{"name", "color"}]`)。書き込み時に検証される |
| `color_palettes()` / `set_color_palettes(palettes)` | 利用者の配色パレット(`{名前: [色, ...]}`、組み込みのパレットは含まない) |
| `active_color_cycle()` | いま選ばれているパレットの色 |
| `set_active_color_palette(name)` | パレットを「いま使うパレット」にする(2.1)。組み込み・利用者のパレットか `"Matplotlib既定"`。無い名前は `ValueError`。描いた色は変えず、以後の自動配色が使う |

`Dataset` の中身(`df` や `color` など)を直接書き換えると、Undo もできず再描画もされません。
変更は `set_dataset_properties()` で行ってください。

### プロジェクトにデータを保存する(プラグイン API 2.3)

表や計測条件など、プロジェクトと一緒に持ち運びたいデータは `set_project_data()` で渡します。
JSON にできる値(辞書・リスト・文字列・数値・真偽値・`None`、numpy の数値と配列)を1つだけ持てて、
プラグインごとに分かれています。どのプロジェクトでも使う設定は、今までどおり `data_dir` に保存してください。

```python
class SheetWindow(QWidget):
    def __init__(self, ctx):
        super().__init__(ctx.parent_widget, Qt.WindowType.Window)
        self._ctx = ctx
        ctx.on_project_saving(self._store)   # 保存の直前: 編集中の内容を渡す
        ctx.on_project_loaded(self._load)    # 別のプロジェクトを開いた: 読み直す
        self._load()

    def _store(self):
        # 空なら None(何か入れると、空のタブを閉じるときにも保存の確認が出る)
        self._ctx.set_project_data({"format": 1, "cells": self._cells} if self._cells else None)

    def _load(self):
        data = self._ctx.project_data() or {}
        self._cells = data.get("cells", {})
```

- **画面を開いたままにするプラグインは、2つの通知を両方使ってください。** `on_project_loaded` で読み直さないと、
  前のプロジェクトの内容を、次の保存で新しいプロジェクトに書いてしまいます。
- `on_project_saving` は閉じるときの確認でも呼ばれます。変わっていなければ何もせず、ダイアログは出さないでください。
- 渡した時点で写しを取り、JSON にできるかを確かめます。できなければ `TypeError` / `ValueError` になり、前の値が残ります。
  辞書のキーは文字列になります。
- 本体の Undo の対象にはなりません。形を変えるときに備えて、`"format": 1` のような版を自分で入れておくと安全です。
- プラグインを入れていない Graphica で開いて保存しても、データは残ります。ただし、**2.3 より前の Graphica(v2.7.0 以前)で
  開いて保存すると消えます**。

---

## プラグイン作者向けの設計原則

Graphica本体の設計方針は、プラグインコードにもそのまま当てはまります。

**1. 非破壊: `register_processor` は入力の `Dataset` を書き換えない**

Graphica本体のデータ処理(規格化、Savitzky-Golayフィルタ等)はすべて、元の
データセットをそのまま残し、加工結果を新規データセットとして追加します。
これは型システムで強制されているわけではなく、**規約として** `fn` の実装者
(プラグイン作者)が守るべきルールです。

```python
# 悪い例: 入力Datasetを直接書き換えている
def bad_smooth(dataset, params):
    dataset.df["y"] = dataset.df["y"].rolling(5, center=True).mean()
    return dataset  # 同じオブジェクトを返しているので、元のデータが失われる

# 良い例: 新しいDatasetを作って返す
def good_smooth(dataset, params):
    new_df = dataset.df.copy()
    new_df["y"] = new_df["y"].rolling(5, center=True).mean()
    return Dataset(name=f"{dataset.name} (smoothed)", df=new_df,
                   x_col_name=dataset.x_col_name, y_col_name="y", color=dataset.color)
```

> `Dataset` の `name` / `df` / `x_col_name` / `y_col_name` は必須です。

新規Datasetの追加はGraphica側でUndo/Redoコマンドとしてスタックにpushされる
ため、`good_smooth` のように新しい `Dataset` さえ正しく返せば、Undo対応は
自動的についてきます。逆に元のオブジェクトを書き換えると、Undoで復元される
はずの「元の状態」自体が汚染されてしまいます。

**2. 構造化データ: `register_analyzer` の結果は文字列に詰め込まない**

解析結果を1本のフォーマット済み文字列(例: `f"peak at x={x}, y={y}"`)として
返すのではなく、`AnalysisResult` の `table`/`annotations`/`new_datasets` という
構造化されたフィールドに分けて返してください。これにより、結果ダイアログでの
表形式表示・CSV出力・注釈のプロットへの反映・派生データセットのUndo管理が、
プラグイン側で何もしなくても本体側の既存機能でそのまま動きます。文字列に
詰め込んでしまうと、これらの機能が一切使えなくなります。

---

## i18n(多言語化)についての制限

プラグイン側からGraphica本体に渡す表示名(`register_panel` のパネルタイトル、
`register_menu_action` のメニューテキスト等)は、**現時点では英語表記のみ
サポート**です。Graphica本体の翻訳レイヤー(`core/i18n.py` の `tr()`)には
統合されません。

これは意図的な設計判断です(`core/plugin_api.py` モジュールdocstringの
「D-3」の項を参照)。もしプラグインが渡す文字列を `tr()` の辞書キーとして
解決しようとすると、プラグイン作者が本体の翻訳辞書の中身を意識しなければ
ならなくなり、プラグインと本体が過剰に結合してしまいます。プラグイン
エコシステムが育ち、多言語対応の需要が具体化した段階で、プラグイン側にも
言語別文字列を渡せる仕組み(例: `name` 引数を `dict` にする等)を改めて
検討する予定であり、今のところの制約であって恒久的な仕様ではありません。

---

## プラグインをテストする(`FakeGraphicaPluginAPI` / `FakePluginContext`)

Graphica本体(GUI/QApplication)を一切起動せずに、`register(api)` が期待通りの
フックを登録しているかを単体テストできます。`core/plugin_testing.py` の
`FakeGraphicaPluginAPI` は、実際の `GraphicaPluginAPI`(`core/plugin_api.py`)と
**同じpublicメソッドシグネチャ**を持つテストダブルです(Graphica本体側の契約
テスト `tests/test_plugin_api_contract.py` が、新しいフックが追加されるたびに
本物とこのフェイクのシグネチャが一致し続けることを機械的に保証しています。
プラグイン作者はこの仕組みの中身を知る必要はなく、「フェイクは信用してよい」
とだけ理解していれば十分です)。

例: 先ほどの `hello_plugin` を、Qtを一切importせずにpytestでテストする。

```python
# my_plugin/__init__.py
def _say_hello(ctx):
    ctx.show_message("Hello from a plugin!")

def register(api):
    api.register_menu_action("Say Hello", _say_hello, shortcut="Ctrl+Shift+H")
```

```python
# tests/test_my_plugin.py
from graphica.plugin.testing import FakeGraphicaPluginAPI, FakePluginContext
from my_plugin import register

def test_hello_menu_action_shows_a_message():
    api = FakeGraphicaPluginAPI(plugin_name="hello")
    register(api)

    action = api.menu_actions[0]
    assert (action.text, action.shortcut) == ("Say Hello", "Ctrl+Shift+H")

    ctx = FakePluginContext(plugin_name="hello")
    action.callback(ctx)
    assert ctx.messages == [("info", "hello", "Hello from a plugin!")]
```

`FakePluginContext` はメモリ上だけで動く窓口で、本物と同じ検証をします。
`datasets=` / `current=` で初期状態を渡し、`messages`(表示したメッセージ)、
`undo_descriptions`(Undo に積まれた操作)、`redraw_count` で結果を確かめられます。
`select(dataset)` と `fire_datasets_changed()` で通知を送れるので、パネルの更新も試せます。
`project_data=` で保存済みのデータを渡し、`save_project()`(保存の直前の通知を送り、書かれるデータを返す)と
`load_project(data)`(別のプロジェクトを開いたことにする)で、保存と読み込みも試せます。

本番と同じ読み込み経路(manifest の検証 → import → `register(api)`)で確かめるには
`load_plugin_like_graphica` を使います。相対 import の誤りや `api_version` の不一致は、偽物の API では見つかりません。

```python
from graphica.plugin.testing import install_zip_like_graphica, load_plugin_like_graphica

def test_loads_like_graphica(tmp_path):
    api, record = load_plugin_like_graphica("my_plugin", work_dir=str(tmp_path))
    assert record["error"] is None
    assert [a.text for a in api.menu_actions] == ["Say Hello"]

def test_zip_installs(tmp_path):
    name = install_zip_like_graphica("dist/my_plugin-1.0.0.zip", str(tmp_path))
    assert name == "my_plugin"
```

`register_importer`/`register_exporter`/`register_processor`/`register_analyzer`/
`register_panel`/`register_plot_type` も同様に、`api.importers` /
`api.exporters` / `api.processors` / `api.analyzers` / `api.panels` /
`api.plot_types` という辞書に登録内容がそのまま格納されるので、そこを
`assert` すれば検証できます(それぞれの辞書の形は `core/plugin_testing.py`
の各 `register_xxx` 実装を参照してください)。

---

## エラー処理と診断

Graphicaのプラグイン機構は「1箇所の失敗が全体を巻き込まない」ことを一貫した
方針にしています。

- **マニフェスト不正**: `plugin.json` が無い/壊れている/`api_version`不一致
  → そのプラグインの `__init__.py` はimportすらされずスキップ。
- **`register()` 実行時の例外**: そのプラグイン全体の読み込みが失敗として記録
  され、他のプラグインの読み込みには影響しません。
- **依存パッケージ不足**: `plugin.json` の `requires` に列挙したモジュールが
  見つからない場合、明確なメッセージとともにそのプラグインだけスキップ。
- **個々の `register_xxx` 呼び出しの失敗**: 1つのプラグインが複数のフックを
  登録する場合、そのうち1つが例外を投げても、他のフックの登録は続行されます
  (フック単位での隔離)。
- **`register_panel` の `widget_factory` がタブごとに失敗**: そのタブでだけ
  パネルがスキップされ、他のタブ・アプリ本体には影響しません。
- **`on_datasets_changed` などの通知先が例外を出す**: ログに残るだけで、描画や他の通知先は止まりません。

ここまでの場合は**ダイアログは出ず、アプリはクラッシュしません**。
(メニューの `callback` と、processor / analyzer / importer / exporter の実行時の失敗だけは、
プラグイン名付きのエラーとして画面に表示されます。)つまり、
プラグインにタイプミス等の軽微な不具合があると、目に見えるエラーなしに
「何も起きない」ように見えることがあります。プラグインが期待通りに動作
しない場合は、まず `graphica.log`(`%LOCALAPPDATA%\Graphica` 配下)を確認して
ください。詳細な警告メッセージがそこに記録されています。

ユーザーに動作報告してもらう際は、環境設定から出力できる診断情報バンドル
(`core/diagnostics.py` の `build_diagnostic_bundle`。OS/Pythonバージョン・
主要依存パッケージのバージョン等をまとめたzip)も、プラグインが原因の不具合
かどうかを切り分ける手がかりになります。

---

## プラグイン製パネルのスタイルガイド

`register_panel` で追加するパネルには、本体のテーマ(`gui/theme.py` の QSS)が
アプリ全体に適用されるため、**標準の Qt ウィジェットをそのまま使えば本体と同じ見た目・
ダークモードになります**(ボタン・プルダウン・数値の欄・スクロールバーの角丸や矢印も本体と同じ)。
ウィジェット個別に `setStyleSheet` で色を直書きすると、ダークモードで読めなくなるので避けてください。

パネルは左端の帯の「プラグイン」ページ(幅 280px)に入ります。横に長い行は入らないので、
ボタンは縦に並べるか、名前を短くしてください。

### 本体と同じ部品(`graphica.plugin.ui`、プラグイン API 2.2)

インスペクタと同じ節・スイッチ・選択肢のボタンを、プラグインのパネルでも使えます。
画面の部品を読み込むので、`import` はパネルを作る関数の中で行ってください
(計算だけの単体テストでは読み込まれないように)。

```python
def make_panel(ctx):
    from PySide6.QtWidgets import QCheckBox, QSpinBox, QVBoxLayout, QWidget
    from graphica.plugin import ui

    panel = QWidget()
    layout = QVBoxLayout(panel)
    smoothing = QCheckBox("平滑化")                 # 見出しのスイッチ(オフの間は中身を畳む)
    box, form = ui.section("前処理", switch=smoothing)
    form.addRow("窓の幅", QSpinBox())
    mode = ui.SegmentedControl()                     # QComboBox と同じ呼び方ができる選択肢のボタン
    for label, value in (("線", "line"), ("点", "point")):
        mode.addItem(label, value)
    form.addRow("表示", mode)
    form.addRow(ui.make_switch(QCheckBox("ピークに名前を付ける")))
    layout.addWidget(box)
    layout.addStretch(1)
    return panel
```

| 名前 | 使い方 |
|---|---|
| `section(title, opened=True, switch=None)` | 見出しを押して開閉できる節。`(節の部品, 中身の QFormLayout)` を返す。`switch` に QCheckBox を渡すと見出しの右端のスイッチになる |
| `make_switch(checkbox)` | QCheckBox をスイッチの見た目にする(値と `toggled` はそのまま) |
| `SegmentedControl` | 選択肢のボタン。`addItem(text, data, tooltip)`・`currentIndex()`・`currentData()`・`setCurrentIndex()`・`currentIndexChanged` |
| `theme_color(name)` | 今のテーマの色(`"accent"`、`"text_muted"`、`"surface"` など。`ui.THEME_COLOR_NAMES`)。自前で描く部品は、描くたびにこれで色を読む |
| `show_toast(widget, text)` | ウィンドウの右下に短い知らせを出して消す(「書き出しました」など) |

開閉やスイッチの動きは本体と同じく、環境設定の「画面の動き」に従います。

---

## 1.0 からの移行

プラグイン API 2.0 で、プラグインは Graphica 本体の内部(`PlotterApp`)を受け取らなくなりました。

| 1.0 | 2.0 |
|---|---|
| `plugin.json` の `"api_version": "1.0"` | `"api_version": "2.0"` |
| メニューの `callback(main_window)` | `callback(ctx)` |
| `main_window._get_current_dataset()` | `ctx.current_dataset()` |
| `main_window._get_selected_datasets()` | `ctx.selected_datasets()` |
| `main_window.project.datasets` | `ctx.datasets()` |
| `QMessageBox.information(main_window, ...)` | `ctx.show_message(...)` |
| パネルの `widget_factory(project, undo_stack)` | `widget_factory(ctx)` |
| `FakeGraphicaPluginAPI().menu_actions[0]` はタプル | `.text` / `.callback` / `.shortcut` を持つ `PluginMenuAction` |
| `from core.dataset import Dataset` など本体内部からの import | `from graphica.plugin import Dataset`(テストは `graphica.plugin.testing`) |
| テストで `core.plugin_api.PluginManager` を直接使う | `load_plugin_like_graphica(folder)` |
| テストで `core.plugin_install.install_plugin_zip` | `install_zip_like_graphica(zip_path, target_dir)` |

processor / analyzer / importer / exporter / plot_type / fit_function の書き方は変わりません。
