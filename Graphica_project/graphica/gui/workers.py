"""データファイルの読み込み(TaskRunner で別スレッドで動かす関数)と、文字コード・区切り文字の判定。"""
import csv
import dataclasses
import functools
import numbers
import re

import pandas as pd

from graphica.core import date_reading, number_reading
from graphica.core.dataset import column_key
from graphica.gui import column_alignment

# 順に試す文字コード。utf-8-sig は BOM の有無どちらの UTF-8 も読める。latin-1 は必ず読める最後の手段。
# UTF-16 は入れない(cp932 や latin-1 が例外を出さずに化けた結果を返す)。BOM で別に見分ける。
CSV_ENCODING_FALLBACKS = ['utf-8-sig', 'cp932', 'latin-1']

# 組み込みで読める拡張子。開くダイアログ、ドラッグ&ドロップ、フォルダ一括取り込み、プレビューがすべてここを見る。
# 区切り文字付きテキストは CSV と同じく文字コードと区切りを判定する。.xlsx は openpyxl、.xls は xlrd。
DELIMITED_TEXT_EXTENSIONS = ('.csv', '.txt')
EXCEL_EXTENSIONS = ('.xlsx', '.xls')
BUILTIN_DATA_FILE_EXTENSIONS = DELIMITED_TEXT_EXTENSIONS + EXCEL_EXTENSIONS


def is_delimited_text_file(file_path):
    return bool(file_path) and file_path.lower().endswith(DELIMITED_TEXT_EXTENSIONS)


def is_excel_file(file_path):
    return bool(file_path) and file_path.lower().endswith(EXCEL_EXTENSIONS)


def excel_engine_for(file_path):
    """openpyxl は .xls を読めないので、拡張子で xlrd と使い分ける。"""
    return 'xlrd' if file_path.lower().endswith('.xls') else 'openpyxl'


def pandas_separator(delimiter):
    """(sep, engine)。空白は空白の連続とみなす(桁揃えの空白で空の列が大量にできないように)。正規表現は python エンジン。"""
    if delimiter == ' ':
        return r'\s+', 'python'
    if len(delimiter) == 1:
        return delimiter, 'c'
    return delimiter, 'python'


# ヘッダー行の指定。1 以上は列名の行(1 始まり)、NO_HEADER_ROW は見出しなし、None は自動判定。Dataset に保存する値
NO_HEADER_ROW = 0

# 見出しなしと自動判定して読んだ表の attrs に付ける印(プレビューの「ヘッダー行」の初めの値になる)
_HEADERLESS_ATTR = "graphica_headerless"


def numbered_column_name(position):
    """見出しの無い表の列名。position は 0 始まり。保存した列の選択と結び付くので、表示言語で変えない。"""
    return f"列{position + 1}"


def _is_number_text(value):
    """"1_2" は float() では 12 になるが、pandas は数値として読まない(試料名のことがある)。"""
    if not isinstance(value, str) or "_" in value:
        return False
    try:
        float(value)
    except ValueError:
        return False
    return True


def _is_number_cell(value):
    return isinstance(value, numbers.Number) and not isinstance(value, bool) and not pd.isna(value)


def detect_header_row(read):
    """1行目の欄がすべて数値なら NO_HEADER_ROW、それ以外は 1。read は header を決めていない pandas の読み込み関数。"""
    try:
        head = read(header=None, nrows=2, dtype=str, keep_default_na=False)
    except ValueError:  # 読めない理由は、続けて行う本来の読み込みが伝える
        return 1
    if head.empty:
        return 1
    first_row = list(head.iloc[0])
    while first_row and first_row[-1] == "":  # 行末の区切り文字
        first_row.pop()
    if not first_row or not all(_is_number_text(value) or number_reading.is_number_text(value) for value in first_row):
        return 1
    return NO_HEADER_ROW


def read_with_header_row(read, header_row):
    if header_row != NO_HEADER_ROW:
        return read(header=header_row - 1)
    df = read(header=None)
    # 列名は元の位置で付ける。usecols で選んだ表も、全列を読み直したときと同じ名前になる
    df.columns = [numbered_column_name(position) for position in df.columns]
    return df


def _has_every_column(df):
    """見出しより列の多い表では、pandas が左端の列を行の名前にしてしまい、表から消える。"""
    return df.empty or isinstance(df.index, pd.RangeIndex)


def _read_aligned(read, header_row, scan, unnamed):
    """見出しと列の数が合わない表も、値を捨てずに読む。scan は行ごとの欄の数を調べる関数(合わないときだけ呼ぶ)。"""
    try:
        df = read_with_header_row(read, header_row)
    except pd.errors.ParserError:
        df = None
    if df is not None and _has_every_column(df):
        return df
    return column_alignment.read_every_column(read, header_row, scan(), unnamed, numbered_column_name)


def read_delimited_text(file_path, encoding, delimiter, header_row, automatic, unnamed=column_alignment.UNNAMED_FIRST,
                        engine=None, nrows=None):
    """区切り文字付きテキストを読む。(DataFrame, 前後の行を除いて数値の表だけを読んだときの NumericTable)

    automatic は、利用者が読み方を指定していないとき。数値の表を挟む説明の行を疑う。
    """
    read = text_table_reader(file_path, encoding, delimiter, engine=engine, nrows=nrows)
    scan = functools.lru_cache(functools.partial(column_alignment.scan_file_rows, file_path, encoding, delimiter))
    if not automatic:
        return _read_aligned(read, header_row, scan, unnamed), None
    df = error = None
    looks_like_table = False
    try:
        df = read_with_header_row(read, header_row)
        # 数値の列が1つでもあれば、説明の行を疑わない。1行目の欄が1つだけの表は、見出しではなく説明のことが多い
        looks_like_table = has_numeric_column(df) and (_has_every_column(df) or df.shape[1] > 1)
    except pd.errors.ParserError as e:
        error = e
    if not looks_like_table and not column_alignment.every_row_is_numeric(scan(), header_row):
        found = read_numeric_table(file_path, encoding)
        if found is not None:
            table_df, table = found
            return (table_df.head(nrows) if nrows else table_df), table
    if df is None or not _has_every_column(df):
        df = column_alignment.read_every_column(read, header_row, scan(), unnamed, numbered_column_name)
    if error is not None and not has_numeric_column(df):
        raise error
    return df, None


def mark_headerless(df):
    df.attrs[_HEADERLESS_ATTR] = True
    return df


def take_detected_header_row(df):
    """読んだときに自動判定したヘッダー行。印はデータセットに残さないよう外す。"""
    return NO_HEADER_ROW if df.attrs.pop(_HEADERLESS_ATTR, False) else 1


def text_table_reader(file_path, encoding, delimiter, column_widths=None, engine=None, **options):
    """区切り文字か固定長の列幅を決めた pandas の読み込み関数。column_widths は None なら区切り文字、空なら列幅を推測。"""
    if column_widths is not None:
        if column_widths:
            options["widths"] = column_widths
        return functools.partial(pd.read_fwf, file_path, encoding=encoding, **options)
    sep, default_engine = pandas_separator(delimiter)
    return functools.partial(pd.read_csv, file_path, encoding=encoding, sep=sep,
                             engine=engine or default_engine, **options)


def read_excel_sheet(file_path, sheet_name=0, header_row=None, **options):
    read = functools.partial(pd.read_excel, file_path, sheet_name=sheet_name,
                             engine=excel_engine_for(file_path), **options)
    if header_row is not None:
        return read_with_header_row(read, header_row)
    df = read(header=0)
    # 見出しが同じ数値だと pandas が ".1" を付けて文字にするので、1つでも数値があれば元のセルで確かめる
    if any(_is_number_cell(column) for column in df.columns):
        headerless = read_with_header_row(read, NO_HEADER_ROW)
        if len(headerless) and all(_is_number_cell(value) for value in headerless.iloc[0]):
            return mark_headerless(headerless)
    return df


def read_pasted_text(text, header_row=None, unnamed=column_alignment.UNNAMED_FIRST):
    import io

    delimiter = detect_clipboard_delimiter(text)

    def read(**options):
        return pd.read_csv(io.StringIO(text), sep=delimiter, engine="python", **options)

    def scan():
        return column_alignment.scan_rows(io.StringIO(text), delimiter)

    if header_row is not None:
        return _read_aligned(read, header_row, scan, unnamed)
    detected = detect_header_row(read)
    df = _read_aligned(read, detected, scan, unnamed)
    return mark_headerless(df) if detected == NO_HEADER_ROW else df


def rename_columns(df, column_names):
    """読み込みのときに付けた列名 {元の列名: 付けた列名} を当てる。"""
    if column_names:
        df.columns = [column_names.get(column_key(column), column) for column in df.columns]
    return df


def _detect_bom_encoding(file_path):
    """BOM から文字コードを判定する。無ければ None。"""
    with open(file_path, 'rb') as f:
        head = f.read(4)
    if head.startswith(b'\xff\xfe') or head.startswith(b'\xfe\xff'):
        return 'utf-16'
    if head.startswith(b'\xef\xbb\xbf'):
        return 'utf-8-sig'
    return None


def _csv_encoding_candidates(file_path):
    """BOM の判定を先頭に、CSV_ENCODING_FALLBACKS を並べた候補(読み込みと判定で順序を共有する)。"""
    bom_encoding = _detect_bom_encoding(file_path)
    candidates = [bom_encoding] if bom_encoding else []
    candidates += [e for e in CSV_ENCODING_FALLBACKS if e not in candidates]
    return candidates


def detect_csv_encoding(file_path):
    """テキストとしてデコードできる最初の文字コード。DataFrame にはしないので軽い。"""
    last_error = None
    for encoding in _csv_encoding_candidates(file_path):
        try:
            with open(file_path, encoding=encoding) as f:
                f.read()
            return encoding
        except UnicodeDecodeError as e:
            last_error = e
            continue
    raise ValueError(
        f"CSVファイルの文字コードを判定できませんでした "
        f"(試行: {', '.join(CSV_ENCODING_FALLBACKS)})。詳細: {last_error}"
    )


def _is_decimal_comma_row(fields):
    """「0,50」のような、小数点がコンマの数値だけの行。"""
    return any(',' in field for field in fields) and all(
        number_reading.is_number_text(field) for field in fields if field.strip())


def _separates_decimal_commas(lines, delimiter):
    """「0,50;1,25」のような行では、Sniffer がコンマを区切りとみなすことがある。"""
    rows = [line.split(delimiter) for line in lines if line.strip()]
    split = [fields for fields in rows if len(fields) > 1]
    decimal = sum(_is_decimal_comma_row(fields) for fields in split)
    # 見出しと、欠測などの行が混ざっていてもよい
    return decimal >= 1 and len(split) * 2 > len(rows) and decimal * 2 >= len(split)


def _sniff_delimiter_from_text(sample_text):
    """カンマ・タブ・セミコロン・空白のどれかを推測する。判定できなければカンマ。"""
    if not sample_text.strip():
        return ','
    for delimiter in '\t;':
        if _separates_decimal_commas(sample_text.splitlines(), delimiter):
            return delimiter
    try:
        dialect = csv.Sniffer().sniff(sample_text, delimiters=',\t; ')
        return dialect.delimiter
    except csv.Error:
        # 見出しと行で欄の数が違う短い表は Sniffer が判定できない。カンマが無く、どの行にもある文字なら区切りとみなす
        lines = [line.strip() for line in sample_text.splitlines() if line.strip()]
        if ',' not in sample_text:
            for delimiter in '\t; ':
                if all(delimiter in line for line in lines):
                    return delimiter
        return ','


def detect_csv_delimiter(file_path, encoding, sample_lines=50):
    lines = []
    try:
        with open(file_path, encoding=encoding, errors='replace') as f:
            for _ in range(sample_lines):
                line = f.readline()
                if not line:
                    break
                lines.append(line)
    except OSError:
        return ','
    return _sniff_delimiter_from_text(''.join(lines))


def detect_clipboard_delimiter(text, sample_lines=50):
    """クリップボードの区切り文字(Excel からのコピーはタブ、CSV の文字列ならカンマなど)。"""
    sample = ''.join(text.splitlines(keepends=True)[:sample_lines])
    return _sniff_delimiter_from_text(sample)


# 測定装置の書き出し(JASCO の TXT など)は、数値の表の前後に測定条件の行が付く。そういうファイルでだけ数値の表を探す
NUMERIC_TABLE_DELIMITERS = ('\t', ',', ';', ' ')
MIN_NUMERIC_TABLE_ROWS = 3


@dataclasses.dataclass
class NumericTable:
    first_line: int  # 0 始まり、表の最初の数値の行
    stop_line: int  # 表の最後の行の次
    delimiter: str
    header: list | None  # 表の直前の行が同じ列数の文字なら列名


def _split_numeric_row(line, delimiter):
    """2 列以上がすべて数値として読めれば、その列の文字列。読めなければ None。"""
    text = line.strip()
    fields = text.split() if delimiter == ' ' else [f.strip() for f in text.split(delimiter)]
    if len(fields) < 2:
        return None
    try:
        for field in fields:
            if not number_reading.is_number_text(field):
                float(field)
    except ValueError:
        return None
    return fields


def find_numeric_table(lines):
    """列数のそろった数値の行が最も長く続くところ。MIN_NUMERIC_TABLE_ROWS 行に満たなければ None。"""
    best = None
    for delimiter in NUMERIC_TABLE_DELIMITERS:
        start, columns = None, 0
        for index, line in enumerate([*lines, '']):
            fields = _split_numeric_row(line, delimiter)
            if fields is not None and start is not None and len(fields) == columns:
                continue
            if start is not None and (best is None or index - start > best.stop_line - best.first_line):
                best = NumericTable(start, index, delimiter, None)
            start, columns = (index, len(fields)) if fields is not None else (None, 0)
    if best is None or best.stop_line - best.first_line < MIN_NUMERIC_TABLE_ROWS:
        return None
    if best.first_line > 0:
        above = lines[best.first_line - 1].strip()
        names = above.split() if best.delimiter == ' ' else [f.strip() for f in above.split(best.delimiter)]
        column_count = len(_split_numeric_row(lines[best.first_line], best.delimiter))
        if above and len(names) == column_count and _split_numeric_row(above, best.delimiter) is None:
            best.header = names
    return best


def read_numeric_table(file_path, encoding):
    """前後の説明の行を除いた数値の表を DataFrame にする。(DataFrame, NumericTable)、見つからなければ None。"""
    import io

    with open(file_path, encoding=encoding) as f:
        lines = f.read().splitlines()
    table = find_numeric_table(lines)
    if table is None:
        return None
    sep, engine = pandas_separator(table.delimiter)
    body = '\n'.join(line.strip() for line in lines[table.first_line:table.stop_line])
    df = pd.read_csv(io.StringIO(body), sep=sep, engine=engine, header=None)
    names = table.header or [numbered_column_name(i) for i in range(df.shape[1])]
    # 同じ列名は read_csv と同じく .1, .2 を付けて分ける
    seen = {}
    unique = []
    for name in names:
        count = seen.get(name, 0)
        unique.append(name if count == 0 else f"{name}.{count}")
        seen[name] = count + 1
    df.columns = unique
    return df, table


def has_numeric_column(df):
    """「1,234」や「0,50」のように、文字のまま読まれた数値だけの列も数える。"""
    return any(pd.api.types.is_numeric_dtype(df[column]) for column in df.columns) or any(
        number_reading.is_number_column(df[column]) for column in df.columns)


# 年(4 桁の数字)を含む値だけを日付とみなす。"12:30" のような時刻だけの文字は、読んだ日の日付が補われてしまう
_YEAR_PATTERN = re.compile(r"\d{4}")


def read_date_columns(df, order=date_reading.MONTH_FIRST):
    """空でない値がすべて日付として読める文字の列を日付型にする(Excel の日付の列と同じ扱い)。

    (df, {列名: DateReading})。2つめは、月と日の順番を決められない列と、1つの順番で読めない(文字のままの)列だけ。
    """
    unclear = {}
    for column in df.columns:
        series = df[column]
        if series.dtype != object:
            continue
        text = series.dropna().astype(str).str.strip()
        text = text[text != ""]
        if text.empty or not text.map(lambda value: _YEAR_PATTERN.search(value) is not None).all():
            continue
        try:
            reading = date_reading.read_dates(text, order)
        except (ValueError, TypeError):
            continue
        if reading.mixed:
            unclear[column] = reading
            continue
        parsed = reading.values
        # タイムゾーンが混ざると日付型にならない(object のまま)
        if parsed.isna().any() or not pd.api.types.is_datetime64_any_dtype(parsed):
            continue
        if reading.undecided:
            unclear[column] = reading
        converted = pd.Series(pd.NaT, index=series.index, dtype=parsed.dtype)
        converted.loc[parsed.index] = parsed
        df[column] = converted
    return df, unclear


def parse_date_columns(df, order=date_reading.MONTH_FIRST):
    return read_date_columns(df, order)[0]


def convert_column_type(values, kind, settings):
    """列の選択で選んだ型("数値" / "文字列" / "日付")にする。(変換した列, 日付のときの DateReading)"""
    if kind == "数値":
        return number_reading.as_numbers(values, settings.get("number_style")), None
    if kind == "日付":
        return date_reading.as_dates(values, settings.get("date_order", date_reading.MONTH_FIRST))
    return values.astype(str), None


def interpret_columns(df, settings, dates=True):
    """読んだままの表の列を、選んだ型・日付の順番・数値の書き方で変換する。"""
    texts = df.copy(deep=False)
    if dates:
        df = parse_date_columns(df, settings.get("date_order", date_reading.MONTH_FIRST))
    df = number_reading.convert_columns(df, settings.get("number_style"))
    for column, kind in (settings.get("column_types") or {}).items():
        if column in df.columns:
            df[column] = convert_column_type(texts[column], kind, settings)[0]
    return df


def read_data_file(file_path, settings=None):
    """データファイルを DataFrame にする。プラグインがその拡張子を登録していればそちらを使う。

    settings は列の選択で変えた読み方(Dataset.source_read_settings)。無い項目は自動判定する。
    """
    settings = settings or {}
    ext = file_path.lower().split('.')[-1]

    from graphica.core.plugin_api import get_plugin_api
    from graphica.core.plugin_types import PluginExecutionError
    api = get_plugin_api()
    importer = api.get_importer_for_extension(ext) if api is not None else None
    if importer is not None:
        try:
            result = importer.loader(file_path)
        except Exception as e:
            raise PluginExecutionError(importer.name, f"「{file_path}」の読み込みに失敗しました: {e}") from e
        if not isinstance(result, pd.DataFrame):
            raise PluginExecutionError(
                importer.name,
                "現在サポートされているのは単一のDataFrameを返すインポーターのみです"
                "(複数シートを返す形式は未対応です)。"
            )
        return rename_columns(result, settings.get("column_names"))

    if is_delimited_text_file(file_path):
        # 区切り文字もここで推測する(カンマで読むとタブ区切りが1列に潰れ、「2列以上必要」で弾かれる)
        encodings = [settings["encoding"]] if settings.get("encoding") else _csv_encoding_candidates(file_path)
        header_row = settings.get("header_row")
        automatic = header_row is None and not settings.get("delimiter") and settings.get("column_widths") is None
        last_error = None
        for encoding in encodings:
            try:
                delimiter = settings.get("delimiter") or detect_csv_delimiter(file_path, encoding)
                read = text_table_reader(file_path, encoding, delimiter, column_widths=settings.get("column_widths"))
                chosen_row = detect_header_row(read) if header_row is None else header_row
                if settings.get("column_widths") is not None:
                    df = read_with_header_row(read, chosen_row)
                else:
                    df, _table = read_delimited_text(
                        file_path, encoding, delimiter, chosen_row, automatic,
                        unnamed=settings.get("unnamed_columns", column_alignment.UNNAMED_FIRST))
            except UnicodeDecodeError as e:
                last_error = e
                continue
            except pd.errors.ParserError as e:
                if not automatic:
                    raise
                last_error = e
                continue
            return rename_columns(interpret_columns(df, settings), settings.get("column_names"))
        raise ValueError(
            f"テキストファイルの文字コードを判定できませんでした "
            f"(試行: {', '.join(CSV_ENCODING_FALLBACKS)})。詳細: {last_error}"
        )
    elif is_excel_file(file_path):
        df = read_excel_sheet(file_path, header_row=settings.get("header_row"))
        df = interpret_columns(df, settings, dates=False)
        return rename_columns(df, settings.get("column_names"))
    else:
        raise ValueError(f"未対応のファイル形式です: {ext}")


def load_data_file_task(file_path, report_progress=None, is_cancelled=None):
    """TaskRunner 用。読み込みは中断できないので、report_progress と is_cancelled は受け取るだけ。"""
    df = read_data_file(file_path)
    if len(df.columns) < 2:
        raise ValueError("データには少なくとも2列必要です。")
    return df
