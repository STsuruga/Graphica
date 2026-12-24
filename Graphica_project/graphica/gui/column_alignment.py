"""区切り文字のテキストで、見出しと列の数が合わない行を、値を捨てたりずらしたりせずに読む。

pandas は、見出しより列の多い表の左端の列を黙って行の名前にし、途中に列の多い行があると読むのをやめる。
"""
import csv
import dataclasses
import re

import pandas as pd

from graphica.core.i18n import tr

# 見出しが列より少ないとき、見出しの無い列がどちらの端にあるか(Dataset.source_read_settings に保存する値)
UNNAMED_FIRST = "first"
UNNAMED_LAST = "last"

# 注意の文に書く行番号の数
MAX_LISTED_LINES = 5


@dataclasses.dataclass
class TextRow:
    line: int  # 1 始まり
    width: int  # 欄の数
    filled: int  # 右端の空欄を除いた欄の数
    numeric: bool  # 空欄のほかはすべて数値で、数値が1つ以上ある


def _is_number(field):
    try:
        float(field)
    except ValueError:
        return False
    return "_" not in field


def _split_rows(lines, delimiter):
    """(行番号, 欄のリスト)。空の行は pandas と同じく数えない。"""
    if len(delimiter) == 1 and delimiter != ' ':
        reader = csv.reader(lines, delimiter=delimiter)
        for fields in reader:
            if fields:
                yield reader.line_num, fields
        return
    pattern = re.compile(r"\s+" if delimiter == ' ' else delimiter)
    for number, line in enumerate(lines, start=1):
        if line.strip():
            yield number, pattern.split(line.strip())


def scan_rows(lines, delimiter):
    rows = []
    for line, fields in _split_rows(lines, delimiter):
        texts = [field.strip() for field in fields]
        filled = max((i for i, text in enumerate(texts, start=1) if text), default=0)
        values = [text for text in texts if text]
        rows.append(TextRow(line, len(fields), filled, bool(values) and all(map(_is_number, values))))
    return rows


def scan_file_rows(file_path, encoding, delimiter):
    with open(file_path, encoding=encoding, newline='') as f:
        return scan_rows(f, delimiter)


def scan_uneven_rows(open_lines, delimiter):
    """どの行も欄の数が同じなら空のリスト。大きいファイルのほとんどはそうなので、欄の中身を見る前に数だけを比べる。"""
    with open_lines() as lines:
        if delimiter != ' ' and len(delimiter) == 1:
            widths = set(map(len, csv.reader(lines, delimiter=delimiter)))
        else:
            widths = {len(fields) for _line, fields in _split_rows(lines, delimiter)}
    if len(widths - {0}) <= 1:
        return []
    with open_lines() as lines:
        return scan_rows(lines, delimiter)


def every_row_is_numeric(rows, header_row):
    return bool(rows[header_row:]) and all(row.numeric for row in rows[header_row:])


def _is_blank(column):
    return bool(column.map(lambda value: pd.isna(value) or (isinstance(value, str) and not value.strip())).all())


def _new_names(positions, taken, column_name):
    names = []
    for position in positions:
        name = column_name(position)
        while name in taken:
            name += "_"
        names.append(name)
    return names


def read_every_column(read, header_row, rows, unnamed, column_name):
    """見出しの無い列にも名前を付けて、全部の行と列を読む。右端の列がすべて空なら、行末の区切り文字なので捨てる。

    read は pandas の読み込み関数、rows は scan_rows の結果、column_name は位置(0 始まり)から列名を作る関数。
    """
    data = rows[header_row:]
    width = max(row.width for row in data)
    if header_row:
        names = list(read(header=header_row - 1, nrows=0, index_col=False).columns)
        width = max(width, len(names))
    else:
        names = [column_name(position) for position in range(_usual_width(data))]
    # 見出しの行も渡すと、pandas はその列数を超える行で止まる
    df = read(header=None, names=range(width), index_col=False, skiprows=data[0].line - 1)
    headed = len(names)
    while width > headed and _is_blank(df.iloc[:, width - 1]):
        width -= 1
    df = df.iloc[:, :width].copy()
    if width > headed and header_row and unnamed == UNNAMED_FIRST and _has_unnamed_columns(rows, header_row, headed):
        names = _new_names(range(width - headed), names, column_name) + names
    else:
        names = names + _new_names(range(headed, width), names, column_name)
    df.columns = names
    return df


def _usual_width(data):
    widths = [row.width for row in data]
    return max(set(widths), key=lambda width: (widths.count(width), width))


def _has_unnamed_columns(rows, header_row, headed):
    """データのどの行も同じ数だけ見出しより多い(一部の行だけ多いのは、その行の間違い)。"""
    data = rows[header_row:]
    return (header_row > 0 and bool(data) and len({row.width for row in data}) == 1
            and max(row.filled for row in data) > headed)


def has_unnamed_columns(rows, header_row):
    return header_row > 0 and len(rows) >= header_row and _has_unnamed_columns(
        rows, header_row, rows[header_row - 1].width)


def unnamed_column_count(rows, header_row):
    return max(row.filled for row in rows[header_row:]) - rows[header_row - 1].width


def _describe_lines(rows):
    listed = ", ".join(str(row.line) for row in rows[:MAX_LISTED_LINES])
    return listed + (" …" if len(rows) > MAX_LISTED_LINES else "")


def alignment_notes(rows, header_row, unnamed):
    """列がずれているかもしれないときに、読み込みの窓で知らせる文。"""
    data = rows[header_row:]
    if not data:
        return []
    headed = rows[header_row - 1].width if header_row else _usual_width(data)
    if has_unnamed_columns(rows, header_row):
        total = max(row.filled for row in data)
        side = tr("右端") if unnamed == UNNAMED_LAST else tr("左端")
        return [tr("見出しは {headed} 列分ですが、データは {total} 列あります。{side}の列に見出しが無いものとして読み込みました。\n"
                   "値と列名の組み合わせを確かめ、違うときは「見出しの無い列」を変えてください。").format(
                       headed=headed, total=total, side=side)]
    notes = []
    long_rows = [row for row in data if row.filled > headed]
    if long_rows:
        notes.append(tr("ほかの行より列の多い行が {count} 行あります({lines} 行目)。"
                        "数値の中のカンマなどで、列がずれていないか確かめてください。").format(
                            count=len(long_rows), lines=_describe_lines(long_rows)))
    short_rows = [row for row in data if row.width < headed]
    if short_rows:
        notes.append(tr("列の足りない行が {count} 行あります({lines} 行目)。足りない欄は、右端から空欄にしました。").format(
            count=len(short_rows), lines=_describe_lines(short_rows)))
    return notes


def left_out_notes(rows, table):
    """数値の表だけを読んだとき、除いた行の中にも数値だけの行があれば知らせる。"""
    left_out = [row for row in rows
                if row.numeric and row.filled > 1 and not table.first_line < row.line <= table.stop_line]
    if not left_out:
        return []
    return [tr("読み込まなかった行の中に、数値の行が {count} 行あります({lines} 行目)。").format(
        count=len(left_out), lines=_describe_lines(left_out))]
