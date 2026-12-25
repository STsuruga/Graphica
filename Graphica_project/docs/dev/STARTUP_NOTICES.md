# 起動時のお知らせの出し方

Graphica の起動の少し後に、1件につき1回だけ小さい窓(題名・2〜3行の文・画像1枚まで・「詳しく見る」「閉じる」)を出せる。
新しい版を公開しなくても、`docs/site/notices.json` を書き換えて master に入れれば出る。

**出す前に、毎回、下の手順で撮った画像と文面をユーザーに見せて、了承を得る。了承の無いものは master に入れない。**
このリポジトリは公開なので、PR を作った時点で文面は誰でも読める。公開前の話は、了承と公開の日が決まるまで PR にも書かない。

## 手順

1. `docs/site/notices.json` に足す(公開前の案は、リポジトリの外の別のファイルに書いてもよい)。
2. 手元で見る。通信はせず、設定にも触れない(`cwd = Graphica_project/`)。

   ```bash
   python scripts/preview_notice.py                       # docs/site/notices.json の1件目
   python scripts/preview_notice.py 案.json --id ID       # 別のファイル・別の1件
   python scripts/preview_notice.py --language en --dark  # 英語・暗い配色
   python scripts/preview_notice.py --save 画像.png       # ユーザーに見せる画像
   python scripts/preview_notice.py --check               # 書き方だけを確かめる
   ```

   「NG」が出たものはアプリでは出ない。「注意」は、出るが意図と違うかもしれないもの(名前を打ち間違えた項目など)。
   このファイルだけの PR ではテストが走らないので、`--check` を必ず流す。
3. ユーザーに画像と文面を見せ、了承を得てから master に入れる。GitHub Pages が自動で公開する(数分)。
4. `https://stsuruga.github.io/Graphica/notices.json` を開いて、中身が変わったことを確かめる。

取り下げるときは、その1件を消して master に入れる。もう出た人の画面からは消せない。

## 書き方

```json
{
  "format_version": 1,
  "notices": [
    {
      "id": "2027-01-sample",
      "title": {"ja": "見本のお知らせ", "en": "Sample notice"},
      "text": {"ja": "1行目の文です。\n2行目の文です。", "en": "First line.\nSecond line."},
      "url": "https://stsuruga.github.io/Graphica/",
      "image": "https://stsuruga.github.io/Graphica/images/fit.png",
      "start": "2027-01-10",
      "end": "2027-02-10",
      "min_version": "2.12.0",
      "max_version": "2.12.3"
    }
  ]
}
```

| 項目 | 必須 | 決まり |
|---|---|---|
| `id` | ○ | 半角の英数字と `.` `_` `-` で64文字まで。**一度使った id は使い回さない**(見た人には二度と出ない)。文を直しても同じ id なら、もう見た人には出ない |
| `title` | ○ | 1行、60文字まで |
| `text` | ○ | 300文字・6行まで(2〜3行が目安)。改行は `\n`。書式やリンクは使えず、書いたとおりの文字で出る |
| `url` | ○ | 「詳しく見る」の行き先。`https://github.com/STsuruga/` か `https://stsuruga.github.io/` の下だけ |
| `image` | | PNG か JPEG、1 MB まで。`docs/site/` に置く。横 400 × 縦 225 に収まるように縮む。読めなければ画像なしで出る |
| `start` / `end` | | 使う人の PC の日付で、両端の日を含む。省けば制限なし |
| `min_version` / `max_version` | | `2.12.0` の形(3つの数字)で、両端の版を含む。省けば制限なし |

- `title` と `text` は言語ごとに書く。その言語が無ければ、先に書いてある言語で出る。
- 期間や版の書き方を間違えると、その1件は出ない(制限なしで出てしまうことはない)。ほかのお知らせには影響しない。
- 複数が当てはまるときは、**先に書いてあるもの**から、1回の起動に1件ずつ出る。急ぎのものは一番上に書く。

## 出ないとき

- お知らせの仕組みは v2.11.0 より後の版から。それより前の版には何も出ない。
- 初めての起動、セーフモード、環境設定の「起動時にお知らせを表示する」がオフ(オフなら通信もしない)。
- その起動で Graphica かプラグインの新しい版の知らせが出たとき(次の起動に回る)。Graphica の新しい版の知らせは起動のたびに出るので、
  **更新していない人には、更新するまで出ない**。古い版の人だけに向けた急ぎの知らせは、新しい版のリリースノートにも書く。
- ほかの窓が2分以上開いたままのとき、オフラインや読み取りの失敗(ログにだけ残る)。どちらも次の起動でまた試す。

## 形を変えるとき

項目を足すだけなら `format_version` は 1 のまま(前の版は知らない項目を無視する)。**相手を絞る項目を足すときは、`min_version` も
書く**(前の版は絞り込みを無視して出してしまう)。前の版が読めなくなる変え方をするときは、`notices.json` は残し、新しい形は別の
ファイル名にする(`format_version` を上げると、前の版は丸ごと無視して何も出さなくなる)。

作り: 判定と読み取りは `core/startup_notice.py`、出す順番と印は `gui/startup_notice_flow.py`、窓は `NoticeDialog`。
見た印は設定 `seen_notice_ids_json`。環境設定の書き出しには、オン・オフだけを入れ、見た印は入れない(別の PC で、まだ見ていない
お知らせが出なくなるため)。
