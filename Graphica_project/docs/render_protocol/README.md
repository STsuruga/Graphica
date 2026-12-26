# ほかのソフトから、Graphica にグラフを描いてもらう(約束 1.0)

`.gra` のファイルを渡すと、Graphica が窓を出さずに描いて、PNG・PDF・SVG に書き出します。絵は、Graphica で開いて「エクスポート」した
ものと同じです。起動したまま次の頼みを待つので、2つ目からは短い時間で返ります。

この文書と [`examples.json`](examples.json)、[`samples/`](samples/) が、約束の元です(ここにしかありません)。呼び出す側のテストにも、
同じ見本を使ってください。見本はどれも計算で作ったデータです。

- 頼む側の動く例: [`scripts/check_render_worker.py`](../../scripts/check_render_worker.py)
- 描く側のコード: `graphica/core/render_protocol.py`(形)、`graphica/gui/render_worker.py`(やりとり)、
  `graphica/gui/project_rendering.py`(描く)

## 1. Graphica を見つける(Windows)

インストーラーは、関連付けを選ばなくても、次の場所に必ず登録します。アンインストールすると消えます。

| | |
|---|---|
| 利用者だけのインストール | `HKEY_CURRENT_USER\Software\Graphica\Install` |
| 全員向けのインストール | `HKEY_LOCAL_MACHINE\Software\Graphica\Install`(64 ビット側) |
| `ExePath` | `Graphica.exe` の場所(引用符なし) |
| `Version` | 版(例 `2.12.0`) |

- 両方にあるときは、`HKEY_CURRENT_USER` を先に見てください。32 ビットのプログラムから読むときは、64 ビット側を指定します
  (`KEY_WOW64_64KEY`)。
- **この登録があれば、描く役があります。** 描く役の無い版(2.11.0 まで)は登録をせず、`--render-worker` を付けて起動すると、ふつうの窓が
  開きます。登録が無ければ起動しないでください。
- 描く役のある版の上に、2.11.0 までのインストーラーで古い版を入れ直すと、登録が新しいまま残ります。`hello` がいつまでも来ないときは、
  これかもしれません。
- `Software\Graphica\Graphica` は利用者の設定です。読み書きしないでください。
- zip 版と pip で入れた版は登録しません。使う人に場所を選んでもらってください(pip の版は `python -m graphica --render-worker …`)。

## 2. 起動して、つなぐ

1. 呼び出す側が、受け口を開きます。Qt なら `QLocalServer`、Windows の名前付きパイプなら `\\.\pipe\<名前>`、macOS などでは UNIX ソケットの
   ファイルです。名前は毎回変え、開いた人だけがつなげる設定(`UserAccessOption`)にします。
2. 合言葉を作って環境変数 `GRAPHICA_RENDER_TOKEN` に入れ、`Graphica.exe --render-worker <受け口の名前>` を起動します。
3. 描く役からつなぎに来て、用意ができたら `hello` を送ります。`token` が渡した合言葉と違えば、つながりを切ってください。

起動してから `hello` までは、ふだん数秒です。入れた後の最初の1回は、PC の書体を調べるので、もっとかかります。

- 起動画面も窓も出ません。Graphica を使っている最中でも、別に動きます。
- **つながりを切ると、描く役は終わります。** 描いている途中なら、その形式を描き終えてから終わります。
- 終了コード: `0` つながりが切れた、`2` 受け口の名前が無い、`3` つなげなかった、そのほかは思わぬ失敗。
- Graphica を更新・アンインストールするとき、インストーラーが描く役を止めます。

## 3. やりとり

1行に1つの JSON(UTF-8、行の終わりは `\n`)です。1行は 1 MiB まで。頼みは送った順に1つずつ描きます。答えを待たずに次を送っても構いません。

知らない項目は、どちらの側も無視します。

### `hello`(描く役 → 呼び出す側、最初に1回)

```json
{"type": "hello", "protocol": [1, 0], "token": "…", "graphica": "2.12.0", "project_format_max": 1,
 "features": ["render.png", "render.pdf", "render.svg", "render.font", "frames"]}
```

- `protocol`: [大きい番号, 小さい番号]。大きい番号が違えば、使わないでください。項目が増えただけなら、小さい番号が上がります。
- `project_format_max`: 開ける `.gra` の `format_version` の上限。
- `features`: できること。`render.font` は `font_pt` と `font`、`frames` は `frames_mm` です。

### `render`(呼び出す側 → 描く役)

```json
{"type": "render", "id": 12, "project": "C:/…/p1.gra", "size_mm": [85.0, 60.0], "dpi": 300,
 "outputs": {"png": "C:/…/r12.png", "pdf": "C:/…/r12.pdf"}, "font_pt": 8, "font": "Arial"}
```

| 項目 | | 意味 |
|---|---|---|
| `id` | 必ず | 整数。答えに同じ番号が付く |
| `project` | 必ず | `.gra`(か `.graphica`)のファイル。省かない場所で書く。書き換えない |
| `size_mm` | 必ず | [幅, 高さ](mm) |
| `outputs` | 必ず | {形式: 書き出し先}。形式は `png`・`pdf`・`svg`。省かない場所で書く。**書いた順に作る**。同じ名前のファイルは置き換える |
| `dpi` | 300 | 解像度。余白は描く解像度でわずかに変わるので、PDF と SVG だけのときも、比べる PNG と同じ値にする |
| `transparent` | `false` | 背景を透明にする |
| `svg_text_as_path` | `false` | SVG の文字を図形にする。`false` なら文字のまま残る |
| `crop_outside_frame` | `false` | PDF と SVG で、枠の外にはみ出した線や点を、隠すのでなく取り除く(PowerPoint で図形に直すとき用) |
| `font_pt` | プロジェクトのまま | 文字の大きさ(pt、1000 まで)。4章 |
| `font` | プロジェクトのまま | 書体の名前。4章 |

1辺が 65,535 画素を超える大きさは `bad_request` です。

### `rendered`(形式を1つ書き終えるごとに)

```json
{"type": "rendered", "id": 12, "output": "png", "size_mm": [85.0, 60.0], "frames_mm": [[12.1, 4.0, 70.2, 45.3]],
 "fonts": ["Arial"], "warnings": []}
```

ファイルを書き終えてから送ります。`outputs` の数だけ来ます。

- `size_mm`: 書き出した大きさ。頼んだとおりなら、頼んだ数字のまま返ります。**文字が収まらないほど小さいときは、縮めたり切ったりせず、
  大きくして**実際の大きさを返します(`size_changed` も付きます)。
- `frames_mm`: 軸の枠ごとの [左, 上, 幅, 高さ](mm、絵の左上から)。枠の線の中心の位置です。順番は Graphica のサブプロットの番号
  (左上から右へ、次の段へ)。カラーバーと、図の中の拡大図は入りません。
- `fonts`: 絵の文字に使った書体の名前。1つの文字列に、いくつかの書体を使うことがあります(英字と日本語、数式)。
- `warnings`: `{"code", "message"}` の並び。絵は出たが、知らせたいことです。`message` は日本語の説明です。

| `warnings` の `code` | |
|---|---|
| `size_changed` | 収まらないので、頼んだより大きくした |
| `layout_not_fitted` | 図が小さく、余白を文字に合わせて取れなかった |
| `glyph_missing` | どの書体にも無い文字がある(□ で出ている) |
| `annotation_not_drawn` | 描けなかった注釈がある |
| `map_without_data` | 2D マップにするデータが無い |
| `single_color` | 値や密度で色分けできず、1色で描いた |
| `not_smoothed` | なめらかな線にできず、点を直線で結んだ |

知らない `code` が増えることがあります。

### `error`

```json
{"type": "error", "id": 12, "code": "plugin_missing", "message": "…"}
```

描く役は止まらず、次の頼みを受けます。1つの頼みに `error` は1回だけで、その頼みの残りの形式は作りません。先に `rendered` を返した形式の
ファイルは残ります。書きかけのファイルは残りません。

| `code` | |
|---|---|
| `bad_request` | 頼みの形が違う。JSON として読めないか `id` が読めなければ、`id` は `null` |
| `project_too_new` | もっと新しい Graphica で保存したファイル |
| `project_broken` | 読めない、無い、または描くグラフが無い |
| `plugin_missing` | 描くのに要るプラグインが無いか、この PC で無効になっている |
| `font_missing` | `font` の書体がこの PC に無い |
| `render_failed` | 描けない、または書き出せない。書き出しの失敗なら `output` に形式が入る |

## 4. 文字の大きさと書体

`font_pt` と `font` は、片方だけでも使えます。省くと、プロジェクトで決めたままで、絵は1画素も変わりません。

- **`font_pt` の大きさになるもの**: タイトル、軸の名前、目盛りの数字(×10⁵ などの桁も)、凡例、カラーバーの文字。上付き・下付きは、
  いつもの比で小さくなります。
- **元の軸の名前との比を保って変わるもの**: 注釈、点のラベル、(a) (b)、図の中の拡大図の文字。たとえば軸の名前が 10 pt、注釈が 9 pt の
  グラフに `font_pt: 5` を頼むと、注釈は 4.5 pt になります。
- `font` は、上の全部の文字に使います。その書体に無い文字(Arial の日本語など)は、ほかの書体で描きます。日本語と数式が混ざった文字列は、
  全体が日本語の書体になります。数式の中は、いつもの数式の書体(DejaVu Sans)のままです。使った書体は、全部 `fonts` で返ります。
- 書体の名前は、英語名でも、Windows に出る日本語名(「游ゴシック」など)でも通ります。
- 余白は、変えた後の文字に合わせて取り直します。線の太さと印の大きさは変わりません。

## 5. いつも同じこと

- 点を間引かず、ライト配色で描きます。画面をマウスで動かした表示範囲は使いません。
- フィットなどは計算し直しません。保存してある結果を描きます。
- 利用者の設定、自動保存、最近使ったファイルは書き換えません。プラグインは、この PC で有効なものを使います。
- うまくいかなかった理由は、Graphica のログ(`%LOCALAPPDATA%\Graphica\graphica.log`)にも残ります。

## 6. 見本

`examples.json` は、頼みと、返るはずの答えの一覧です。上から順に、1つの描く役に続けて頼みます。

- `project`: このフォルダから見た場所。頼むときは、省かない場所に直す。
- `request`: `type`・`id`・`project`・`outputs` のほかの項目。
- `outputs`: 頼む形式。書き出し先は、頼む側で決める。
- `expected`: `error` があれば、その種類のエラー。無ければ、`frames` は枠の数、`warnings` は `code` の並び、`fonts` は書体の並び、
  `grows` は頼んだより大きくなること。書いていないものは、PC で変わるか、比べなくてよいものです。

見本を変えるときは `scripts/make_render_samples.py` を直して作り直します。
