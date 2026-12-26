"""お知らせの JSON を確かめ、出る窓を手元で見る(docs/dev/STARTUP_NOTICES.md)。cwd = Graphica_project/。

    python scripts/preview_notice.py [JSON] [--id ID] [--language ja|en] [--dark] [--save 画像.png]
    python scripts/preview_notice.py [JSON] --check       # 書き方だけを確かめる(窓は出さない)

JSON を省くと docs/site/notices.json。通信はせず、設定にも触れない(「次回から表示しない」に印を付けても残らない)。期間と版に関わらず出す。
画像は、公開前でも見られるよう docs/site/ の下のファイルを使う。誤りがあれば終了コード 1。
"""
import argparse
import datetime
import json
import os
import sys
import urllib.parse

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_DIR = os.path.join(PROJECT_ROOT, "docs", "site")
SITE_URL = "https://stsuruga.github.io/Graphica/"
sys.path.insert(0, PROJECT_ROOT)


def check_file(path):
    """(正しいお知らせ, 誤り, 気を付けること)。"""
    from graphica.core.startup_notice import KNOWN_KEYS, MAX_JSON_BYTES, parse_notices

    if os.path.getsize(path) > MAX_JSON_BYTES:
        return [], [f"ファイルが大きすぎます(上限 {MAX_JSON_BYTES} バイト)"], []
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except ValueError as e:
        return [], [f"JSON として読めません: {e}"], []
    notices, problems = parse_notices(data)
    cautions = []
    for entry in data.get("notices", []) if isinstance(data, dict) and isinstance(data.get("notices"), list) else []:
        unknown = sorted(set(entry) - KNOWN_KEYS) if isinstance(entry, dict) else []
        if unknown:
            cautions.append(f"{entry.get('id')}: 知らない項目は無視されます: {', '.join(unknown)}")
    for notice in notices:
        if notice.end is None:
            cautions.append(f"{notice.id}: end がありません(印を付けずに閉じた人には、取り下げるまで起動のたびに出ます)")
        for key, texts in (("title", notice.title), ("text", notice.text)):
            missing = [language for language in ("ja", "en") if language not in texts]
            if missing:
                cautions.append(f"{notice.id}: {key} に {' と '.join(missing)} の文がありません")
        if notice.image and not notice.image.startswith(SITE_URL):
            cautions.append(f"{notice.id}: 画像は docs/site/ に置いてください(github.com の画像は出ないことがあります)")
        elif notice.image and local_image(notice) is None:
            problems.append(f"{notice.id}: 画像が docs/site/ にないか、大きすぎます: {notice.image}")
    return notices, problems, cautions


def local_image(notice):
    from graphica.core.startup_notice import MAX_IMAGE_BYTES

    if not notice.image.startswith(SITE_URL):
        return None
    path = os.path.join(SITE_DIR, urllib.parse.unquote(urllib.parse.urlsplit(notice.image[len(SITE_URL):]).path))
    if not os.path.isfile(path) or os.path.getsize(path) > MAX_IMAGE_BYTES:
        return None
    with open(path, "rb") as f:
        return f.read()


def show(notice, language, dark, save_path):
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from graphica.__main__ import APP_FONT_FAMILIES, APP_FONT_POINT_SIZE
    from graphica.core.i18n import set_language
    from graphica.core.startup_notice import localized
    from graphica.gui import theme
    from graphica.gui.dialogs import NoticeDialog
    from graphica.gui.startup_notice_flow import decode_image

    app = QApplication.instance() or QApplication(sys.argv[:1])
    font = QFont()
    font.setFamilies(APP_FONT_FAMILIES)
    font.setPointSizeF(APP_FONT_POINT_SIZE)
    app.setFont(font)
    set_language(language)
    theme.apply_theme(app, dark)
    data = local_image(notice)
    image = decode_image(data)
    if data is not None and image is None:
        print("NG: 画像を PNG か JPEG として読めません")
    dialog = NoticeDialog(localized(notice.title, language), localized(notice.text, language), image)
    if save_path:
        dialog.show()
        for _ in range(10):
            app.processEvents()
        dialog.grab().save(save_path)
        print(save_path)
    else:
        if dialog.exec() == NoticeDialog.DialogCode.Accepted:
            print("「詳しく見る」の行き先:", notice.url)
        print("次の起動:", "もう出ない" if dialog.dont_show_again_checkbox.isChecked() else "また出る")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", default=os.path.join(SITE_DIR, "notices.json"))
    parser.add_argument("--id", help="出すお知らせ(省くと最初の1件)")
    parser.add_argument("--language", choices=("ja", "en"), default="ja")
    parser.add_argument("--dark", action="store_true")
    parser.add_argument("--save", help="窓を出したままにせず、この PNG に保存する")
    parser.add_argument("--check", action="store_true", help="書き方だけを確かめる")
    args = parser.parse_args()

    from graphica.core.startup_notice import is_due
    from graphica.core.version import __version__

    notices, problems, cautions = check_file(args.path)
    for problem in problems:
        print("NG:", problem)
    for caution in cautions:
        print("注意:", caution)
    for notice in notices:
        due = "今日、この版で出る" if is_due(notice, __version__, datetime.date.today()) else "今日、この版では出ない"
        print(f"OK: {notice.id}({due}: {notice.start or '-'} 〜 {notice.end or '-'}、"
              f"{notice.min_version or '-'} 〜 {notice.max_version or '-'})")
    if not args.check:
        chosen = next((n for n in notices if args.id in (None, n.id)), None)
        if chosen is None:
            print("出すお知らせがありません")
        else:
            show(chosen, args.language, args.dark, args.save)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
