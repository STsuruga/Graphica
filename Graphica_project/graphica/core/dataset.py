import json
import uuid
import warnings
import numpy as np
import pandas as pd
from dataclasses import dataclass, field, fields, MISSING
from typing import Any

from graphica.core.cell_values import decode_cells, encode_cells
from graphica.core.marker_style import DEFAULT_MARKER_EDGE_WIDTH, MARKER_EDGE_SAME, MARKER_FILL_SOLID

# 線種は短い記号('-')とコンボの表示名('solid')の両方で保存されている。保存値は書き換えず
# (既存のプロジェクトのため)、表示と比較の直前に揃える。
LINESTYLE_NAMES = ('solid', 'dashed', 'dotted', 'dashdot')
_LINESTYLE_ALIASES = {
    '-': 'solid', 'solid': 'solid',
    '--': 'dashed', 'dashed': 'dashed',
    ':': 'dotted', 'dotted': 'dotted',
    '-.': 'dashdot', 'dashdot': 'dashdot',
}


def linestyle_name(value: Any) -> str | None:
    """プロパティ欄の表示名に揃える。線を描かない値や未知の値は None。"""
    if value is None:
        return None
    return _LINESTYLE_ALIASES.get(str(value).strip().lower())

# 列名を参照するフィールド。列名を変えたり文字列にそろえたりするときは、これらも一緒に変える
COLUMN_REFERENCE_FIELDS = (
    'x_col_name', 'y_col_name', 'x_err_col_name', 'y_err_col_name', 'point_label_col_name', 'z_col_name',
)


def column_key(column: Any) -> str:
    """列名の文字列。JSON が辞書のキーを文字列にするのと同じ形(1.5 → '1.5'、3 → '3')。

    Excel の数値の見出しなどは数値の列名のまま読まれるが、保存した JSON では辞書のキーが文字列になる。
    """
    if isinstance(column, str):
        return column
    try:
        return str(next(iter(json.loads(json.dumps({column: None})))))
    except TypeError:
        # numpy の整数など、json がキーにできない型
        return str(column)


def with_string_columns(df: Any) -> Any:
    """列名をすべて文字列にした DataFrame。もとから文字列ならそのものを返す(呼び出し元の表は変えない)。"""
    if all(isinstance(c, str) for c in df.columns):
        return df
    renamed = df.copy(deep=False)
    renamed.columns = [column_key(c) for c in df.columns]
    return renamed


# z_col_name の値で点を配色する散布図。値は保存されるので変えない(変えると既存のプロジェクトが Line に戻る)。
# 種類の欄の幅は最長の項目で決まり、長くするとドックに横スクロールバーが出るので 15 文字に収めている。
COLOR_BY_COLUMN_PLOT_TYPE = 'Z-Color Scatter'

# ウォーターフォールのオフセットの決め方(waterfall_offset_mode の値。保存されるので変えない)
# 'step': 段の番号 × オフセット(段ごとに等間隔)。'absolute': その系列をオフセットの分だけそのままずらす
WATERFALL_OFFSET_STEP = 'step'
WATERFALL_OFFSET_ABSOLUTE = 'absolute'


@dataclass
class Dataset:
    """1つの系列のデータと見た目。"""
    
    name: str             # 凡例に出る名前
    df: pd.DataFrame
    x_col_name: str
    y_col_name: str


    def __setattr__(self, name: str, value: Any) -> None:
        """df と masked_row_indices の再代入で visible_df のキャッシュを捨てる。

        df をその場で書き換えたとき(dataset.df[col] = ...)はここを通らないので、invalidate_visible_df_cache() を呼ぶ。
        """
        object.__setattr__(self, name, value)
        if name in ('df', 'masked_row_indices'):
            self.invalidate_visible_df_cache()

    def invalidate_visible_df_cache(self) -> None:
        """df をその場で書き換えた後に呼ぶ(再代入なら自動で捨てられる)。"""
        self.__dict__['_version'] = self.__dict__.get('_version', 0) + 1

    @property
    def visible_df(self) -> pd.DataFrame:
        """masked_row_indices の行を除いた DataFrame。x_data などはすべてここを通る。

        1回の描画で x_data / y_data / 誤差が別々に呼ぶので、版が同じ間はキャッシュを使う。
        """
        version = self.__dict__.get('_version', 0)
        if self.__dict__.get('_visible_df_cache_version') != version:
            if not self.masked_row_indices:
                cache = self.df
            else:
                cache = self.df[~self.df.index.isin(self.masked_row_indices)]
            self.__dict__['_visible_df_cache'] = cache
            self.__dict__['_visible_df_cache_version'] = version
        return self.__dict__['_visible_df_cache']

    @property
    def z_grid(self) -> dict[str, Any] | None:
        """data_kind='2d_grid' の格子({'x_grid', 'y_grid', 'z_grid', 'is_regular'})。それ以外は None。

        散在データの補間は重いのでキャッシュする。列名や補間の設定は版番号を上げないので、キャッシュのキーに含める。
        """
        if self.data_kind != '2d_grid' or not self.z_col_name:
            return None

        from graphica.core.grid_data import compute_z_grid, GridDataError

        resolution_key = tuple(self.grid_resolution) if self.grid_resolution else None
        version = self.__dict__.get('_version', 0)
        cache_key = (
            version, self.x_col_name, self.y_col_name, self.z_col_name,
            self.grid_interp_method, resolution_key, self.grid_keep_gaps,
        )
        if self.__dict__.get('_z_grid_cache_key') != cache_key:
            df = self.visible_df
            if self.z_col_name not in df.columns:
                grid = None
            else:
                try:
                    grid = compute_z_grid(
                        df[self.x_col_name].values, df[self.y_col_name].values,
                        df[self.z_col_name].values,
                        interp_method=self.grid_interp_method, resolution=resolution_key,
                        keep_gaps=self.grid_keep_gaps,
                    )
                except GridDataError:
                    grid = None
            self.__dict__['_z_grid_cache'] = grid
            self.__dict__['_z_grid_cache_key'] = cache_key
        return self.__dict__['_z_grid_cache']

    @property
    def x_data(self) -> np.ndarray:
        """X の列の値(マスクした行を除く)。"""
        return self.visible_df[self.x_col_name].values

    @property
    def y_data(self) -> np.ndarray:
        """Y の列の値(マスクした行を除く)。"""
        return self.visible_df[self.y_col_name].values

    @property
    def x_err_data(self) -> np.ndarray | None:
        """X の誤差の列の値。列が未設定なら None(エラーバーなし)。x_data と長さが揃う。"""
        if self.x_err_col_name and self.x_err_col_name in self.df.columns:
            return self.visible_df[self.x_err_col_name].values
        return None

    @property
    def z_data(self) -> np.ndarray | None:
        """Z の列の値。未設定か列が無ければ None。

        2D マップと 'Z-Color Scatter' の色が使う。visible_df を通すので、マスクしても点と色がずれない。
        """
        if self.z_col_name and self.z_col_name in self.df.columns:
            return self.visible_df[self.z_col_name].values
        return None

    @property
    def y_err_data(self) -> np.ndarray | None:
        """Y の誤差の列の値。x_err_data と同じ。"""
        if self.y_err_col_name and self.y_err_col_name in self.df.columns:
            return self.visible_df[self.y_err_col_name].values
        return None

    # 'Line', 'Scatter', 'Line+Scatter', 'Area', 'Bar', 'Step', 'Density Scatter', 'Z-Color Scatter'、またはプラグインの種類
    plot_type: str = 'Line'
    color: str = '#1f77b4'
    linestyle: str = '-'
    linewidth: float = 1.5
    marker: str = 'o'
    markersize: float = 6.0
    # 'solid'(系列の色で塗る)/ 'hollow'(白抜き)/ 'color'(marker_face_color で塗る)。core/marker_style.py
    marker_fill: str = MARKER_FILL_SOLID
    marker_face_color: str = '#ffffff'
    # 'same'(系列の色)/ 'color'(marker_edge_color)
    marker_edge: str = MARKER_EDGE_SAME
    marker_edge_color: str = '#000000'
    marker_edge_width: float = DEFAULT_MARKER_EDGE_WIDTH
    smoothing: bool = False
    # 'cubic_spline'(200点に補間)/ 'moving_average' / 'median' / 'gaussian'(点の数はそのまま)
    smoothing_method: str = 'cubic_spline'
    alpha: float = 1.0
    # 凡例に出す文字。空ならデータセット名(リストの名前を変えずに凡例だけ変えられる)
    legend_label: str = ""
    hide_from_legend: bool = False

    # 線の色を color から gradient_color2 へ変える。'fill' と 'both' は Area の塗りにも効く
    gradient_enabled: bool = False
    gradient_color2: str = '#ffffff'
    gradient_target: str = 'line'      # 'line' / 'fill' / 'both'

    # ウォーターフォール(積み重ね)。種類とは独立で、同じサブプロットの有効な系列を順に offset ずつずらして重ねる
    waterfall_enabled: bool = False
    waterfall_offset_x: float = 0.0
    waterfall_offset_y: float = 1.0
    waterfall_offset_mode: str = WATERFALL_OFFSET_STEP
    # 手前の系列の下を背景色で塗り、奥の系列を隠す
    waterfall_occlusion_enabled: bool = True

    # 奥の系列ほど Y をわずかに縮めて奥行きを出す
    waterfall_depth_shrink_enabled: bool = False
    # 1段あたりの縮小率(下限は canvas の WATERFALL_DEPTH_SHRINK_MIN_SCALE)
    waterfall_depth_shrink_ratio: float = 0.03

    show_point_labels: bool = False
    # None なら Y の値をラベルにする
    point_label_col_name: str | None = field(default=None)

    # None ならその軸のエラーバーは描かない
    x_err_col_name: str | None = field(default=None)
    y_err_col_name: str | None = field(default=None)

    # 'bar' / 'band' / 'both'
    error_display: str = 'bar'

    # 描画・フィット・解析から除く行。位置ではなく df.index のラベル
    masked_row_indices: list = field(default_factory=list)

    fit_info: str | None = field(default=None)  # 表示用のフィット結果の文字列

    # フィット結果(fit_type, params, param_errors, covariance, r_squared, residuals など)。
    # pickle と JSON の両方で往復できるよう、Python の素の型だけにする。
    fit_result: dict | None = field(default=None)

    # "confidence" / "prediction" / None。df の 'y_lower' / 'y_upper' 列を帯として描く
    fit_band_display: str | None = field(default=None)

    # プラグインの処理・解析が作った系列なら、そのプラグイン名
    source_plugin: str | None = field(default=None)

    # 読み込んだファイルの絶対パス(「再読み込み」用)。ファイルから作っていない系列は None。
    # source_sheet は Excel のシート名(CSV と単一シートでは None)
    source_file: str | None = field(default=None)
    source_sheet: str | None = field(default=None)
    # 列の選択で自動判定から変えた読み方(「再読み込み」が同じ読み方をするため)。すべて自動なら None。
    # header_row(1 始まり、0 は見出しなし)/ encoding / delimiter / column_widths / column_names({元の列名: 付けた列名})
    source_read_settings: dict | None = field(default=None)
    # ファイルから読んだときの中身の控え(data_content.content_of)。再読み込みで編集が消えることを知らせるのに使う。
    # 前の版で読み込んだデータは None
    source_content: dict | None = field(default=None)

    # 欠損値の描き方。描くときだけ効き、データは変えない。
    # 'gap'(線を切る)/ 'ffill'(前の値で埋める)/ 'drop'(除いてつなぐ)
    nan_policy: str = field(default='gap')

    # この系列を作った直近1回の操作({operation, params, source_dataset_ids, source_dataset_names, timestamp})。
    # 全体の履歴は source_dataset_ids を辿って組み立てる。読み込んだデータは None
    provenance: dict | None = field(default=None)

    use_secondary_y: bool = field(default=False)
    subplot_target: int = field(default=0)     # 描画先のサブプロット(0始まり)

    # '2d_grid' なら df は x/y/z の長形式で、z_grid が格子を組み立てる
    data_kind: str = field(default='1d')
    z_col_name: str | None = field(default=None)
    # 散在データの補間: 'linear' / 'cubic' / 'nearest'
    grid_interp_method: str = field(default='linear')
    # [nx, ny]、None なら自動。JSON で tuple が list になるので最初から list
    grid_resolution: list | None = field(default=None)
    # 点が欠けた格子で、欠けた所だけを空ける。False は全体を補間し直す(前の版で作ったマップの見た目)
    grid_keep_gaps: bool = field(default=False)
    # 棒の幅を X の間隔に合わせる。False は幅 0.8(前の版で作った棒の見た目)
    bar_width_from_spacing: bool = field(default=False)
    # vmin / vmax が None ならデータの最小・最大
    colormap: str = field(default='viridis')
    vmin: float | None = field(default=None)
    vmax: float | None = field(default=None)

    # 'heatmap' / 'contour' / 'contour_filled' / 'heatmap_contour'
    map_display_mode: str = field(default='heatmap')
    contour_levels: int = field(default=10)

    # False なら描画とエクスポートから外す(系列は残る)
    visible: bool = field(default=True)
    
    artist: object = field(default=None, repr=False)

    # 名前に依らずに系列を特定する ID
    dataset_id: str = field(default_factory=lambda: uuid.uuid4().hex, repr=False)

    # df はこのクラスのメソッドで変える(Undo のコマンドがこれを呼ぶ)

    def set_cell(self, row_idx: Any, col_name: str, value: Any) -> None:
        if isinstance(value, float) and pd.api.types.is_integer_dtype(self.df[col_name].dtype):
            # pandas は、小数の入らない整数の列を object 型(文字と同じ扱い)にしてしまう
            is_extension = pd.api.types.is_extension_array_dtype(self.df[col_name].dtype)
            self.df[col_name] = self.df[col_name].astype("Float64" if is_extension else float)
        # 列の型に入らない値(bool 列の NaN、日時列の文字列など)は、列を object 型に
        # してから入れる。pandas 3 は暗黙の型変換をやめて例外を出す。
        with warnings.catch_warnings():
            warnings.simplefilter("error", FutureWarning)
            try:
                self.df.loc[row_idx, col_name] = value
            except (FutureWarning, TypeError):
                self.df[col_name] = self.df[col_name].astype(object)
                self.df.loc[row_idx, col_name] = value
        self.invalidate_visible_df_cache()

    def add_row(self) -> None:
        """NaN の行を末尾に足す。

        全体を振り直すと delete_rows が残した欠番(restore_rows に要る)が消えるので、新しいラベルを1つだけ割り当てる。
        """
        new_index = (self.df.index.max() + 1) if len(self.df) > 0 else 0
        new_row = pd.Series([np.nan] * len(self.df.columns), index=self.df.columns, name=new_index)
        self.df = pd.concat([self.df, new_row.to_frame().T])

    def delete_last_row(self) -> None:
        """末尾の行を削除する(add_row の取り消し用)。"""
        if len(self.df) > 0:
            self.df = self.df.drop(self.df.index[-1])

    def delete_rows(self, row_indices: list[Any]) -> None:
        """行を削除する。index は振り直さない(restore_rows が元のラベルで戻すため)。

        削除した行のラベルは masked_row_indices からも消す(残すと、同じラベルで足した新しい行が隠れる)。
        """
        self.df = self.df.drop(row_indices)
        if self.masked_row_indices:
            deleted_set = set(row_indices)
            remaining_mask = [idx for idx in self.masked_row_indices if idx not in deleted_set]
            if len(remaining_mask) != len(self.masked_row_indices):
                self.masked_row_indices = remaining_mask

    def restore_rows(self, deleted_data: pd.DataFrame) -> None:
        """delete_rows で消した行を元のラベルで戻す。

        振り直すと、ほかの削除で空いた欠番がずれ、後続の Undo が別の行を触る。
        """
        restored_df = pd.concat([self.df, deleted_data])
        self.df = restored_df.sort_index()

    def is_column_in_use(self, col_name: str) -> bool:
        """X/Y、または誤差の列として使っているか。"""
        return col_name in (self.x_col_name, self.y_col_name, self.x_err_col_name, self.y_err_col_name)

    def replace_column(self, col_name: str, column_data: pd.Series) -> None:
        """列の値を型ごと入れ替える。無い列なら末尾に足す。"""
        self.df[col_name] = column_data
        self.invalidate_visible_df_cache()

    def add_column(self, col_name: str) -> None:
        if col_name not in self.df.columns:
            self.df[col_name] = np.nan
            self.invalidate_visible_df_cache()

    def remove_column(self, col_name: str) -> None:
        if col_name in self.df.columns:
            self.df = self.df.drop(columns=[col_name])

    def rename_column(self, old_name: str, new_name: str) -> None:
        """列名を変える。X/Y・誤差・点のラベルの列として使っていれば、そちらも新しい名前にする。"""
        if old_name not in self.df.columns or old_name == new_name:
            return
        self.df = self.df.rename(columns={old_name: new_name})
        for field_name in COLUMN_REFERENCE_FIELDS:
            if getattr(self, field_name) == old_name:
                setattr(self, field_name, new_name)
        self._remember_source_column_name(old_name, new_name)

    def source_column_names(self) -> dict[str, str]:
        """{今の列名: ファイルでの列名}。名前を変えた列だけ。"""
        return {given: original for original, given in ((self.source_read_settings or {}).get('column_names') or {}).items()}

    def _remember_source_column_name(self, old_name: str, new_name: str) -> None:
        """ファイルから読んだ列の名前を変えたら、再読み込みでも同じ名前にする。"""
        if not self.source_file:
            return
        original = self.source_column_names().get(old_name, old_name)
        if self.source_content and original not in self.source_content['columns']:
            return  # 後から足した列
        # 取り消しの控えが持つ dict を変えないよう、作り直す
        settings = dict(self.source_read_settings or {})
        names = dict(settings.pop('column_names', None) or {})
        names.pop(original, None)
        if new_name != original:
            names[original] = new_name
        if names:
            settings['column_names'] = names
        self.source_read_settings = settings or None

    def remember_source_content(self) -> None:
        """今の df を、ファイルから読んだままの中身として控える。"""
        self.source_content = self.source_content_of(self.df)

    def source_content_of(self, df: Any) -> dict[str, Any]:
        """ファイルから読んだ表の控え。列はファイルでの名前で控える。"""
        from graphica.core.data_content import content_of

        names = self.source_column_names()
        content = content_of(with_string_columns(df))
        content['columns'] = {names.get(name, name): digest for name, digest in content['columns'].items()}
        return content

    def restore_column(self, col_name: str, column_data: pd.Series) -> None:
        """remove_column で消した列を末尾に戻す。"""
        if col_name not in self.df.columns:
            self.df[col_name] = column_data
            self.invalidate_visible_df_cache()


    def to_dict(self) -> dict:
        """JSON に保存できる dict にする。artist は含めない。"""
        return {**self._settings_to_dict(), 'df': self._df_to_dict(self.df)}

    def _settings_to_dict(self) -> dict:
        """to_dict() のうち、データの表(df)を除いた部分。"""
        result = {}
        for f in fields(self):
            if f.name in ('artist', 'df'):
                continue
            value = getattr(self, f.name)
            if f.name == 'masked_row_indices':
                # numpy.int64 が混ざることがある
                value = [int(v) for v in value]
            result[f.name] = value
        return result

    @classmethod
    def from_dict(cls, data: dict) -> 'Dataset':
        """to_dict() の逆。古いファイルに無いフィールドは既定値で補う。"""
        obj = cls.__new__(cls)
        state = {}
        df_data = data.get('df')
        state['df'] = cls._df_from_dict(df_data) if df_data is not None else pd.DataFrame()
        state['artist'] = None
        for f in fields(cls):
            if f.name in ('df', 'artist'):
                continue
            if f.name in data:
                value = data[f.name]
                if f.name == 'masked_row_indices' and value is not None:
                    value = [int(v) for v in value]
                state[f.name] = value
            elif f.default is not MISSING:
                state[f.name] = f.default
            elif f.default_factory is not MISSING:
                state[f.name] = f.default_factory()
            else:
                # 既定値の無いフィールドが欠けていれば、後の関係ない場所で落ちる前にここで止める
                raise ValueError(
                    f"Datasetの復元に失敗しました: 必須フィールド '{f.name}' がありません。"
                    "壊れているか、対応していない形式のファイルの可能性があります。"
                )
        # 古いファイルの plot_type 'Waterfall' は、今のウォーターフォールのフラグに読み替える
        if state.get('plot_type') == 'Waterfall':
            state['plot_type'] = 'Line'
            state['waterfall_enabled'] = True

        obj.__dict__.update(state)
        obj._use_string_column_names()
        return obj

    def __post_init__(self) -> None:
        self._use_string_column_names()

    def _use_string_column_names(self) -> None:
        """列名と、列名を参照するフィールドを文字列にそろえる。

        数値の列名のままだと、保存(辞書のキーを並べ替えて比べる)・読み戻し・列名の入力欄などが文字列を前提に失敗する。
        """
        if self.df is not None:
            self.df = with_string_columns(self.df)
        for field_name in COLUMN_REFERENCE_FIELDS:
            value = getattr(self, field_name, None)
            if value is not None and not isinstance(value, str):
                setattr(self, field_name, column_key(value))

    @staticmethod
    def _df_to_dict(df: pd.DataFrame) -> dict:
        """dtype を保ったまま JSON にできる dict にする。

        datetime64 と timedelta64 は ISO 8601 の文字列(NaT は None)。float の NaN は json が NaN のまま往復する。
        日付などが混ざった文字の列は、値の種類を 'value_types' に残す(core/cell_values.py)。
        """
        # 辞書のキーは文字列にする(JSON はどのみち文字列にし、数値と混ざると並べ替えられない)
        dtypes = {column_key(col): str(dtype) for col, dtype in df.dtypes.items()}
        data = {}
        value_types = {}
        for col in df.columns:
            series = df[col]
            if pd.api.types.is_datetime64_any_dtype(series):
                data[column_key(col)] = [
                    None if pd.isna(v) else pd.Timestamp(v).isoformat()
                    for v in series
                ]
            elif pd.api.types.is_timedelta64_dtype(series):
                data[column_key(col)] = [None if pd.isna(v) else pd.Timedelta(v).isoformat() for v in series]
            else:
                try:
                    values, marks = encode_cells(series.tolist())
                except TypeError as e:
                    raise TypeError(f"列「{col}」に、保存できない種類の値({e})があります。") from e
                data[column_key(col)] = values
                if marks:
                    value_types[column_key(col)] = marks
        index, index_marks = encode_cells(df.index)
        result = {
            'columns': list(df.columns),
            'index': index,
            'index_dtype': str(df.index.dtype),
            'data': data,
            'dtypes': dtypes,
        }
        # 使わない表のファイルは今までと同じ中身にする
        if value_types:
            result['value_types'] = value_types
        if index_marks:
            result['index_value_types'] = index_marks
        return result

    @staticmethod
    def _dates_from_text(values: list[Any], dtype_str: str, index: Any) -> pd.Series:
        dtype = pd.api.types.pandas_dtype(dtype_str)
        if isinstance(dtype, pd.DatetimeTZDtype):
            # 夏時間のある地域では、行ごとに UTC との差が違う
            return pd.to_datetime(pd.Series(values, index=index, dtype=object), utc=True, format='ISO8601').astype(dtype)
        if dtype == np.dtype('datetime64[ns]'):
            # 書式を決めずに読むと、1 秒未満のある行とない行が混ざった列で失敗する
            return pd.to_datetime(pd.Series(values, index=index), format='ISO8601')
        # ns で表せない年(2262 年より後など)を含むことがある
        return pd.Series(np.array(['NaT' if v is None else v for v in values], dtype=dtype), index=index)

    @staticmethod
    def _df_from_dict(d: dict) -> pd.DataFrame:
        """_df_to_dict() の逆。"""
        columns = d.get('columns', [])
        index = decode_cells(d.get('index', []), d.get('index_value_types', {}))
        data = d.get('data', {})
        dtypes = d.get('dtypes', {})
        value_types = d.get('value_types', {})
        index_dtype = d.get('index_dtype')

        df = pd.DataFrame(index=index)
        if index_dtype:
            # 0 行だと index=[] の dtype が object になって元と食い違う
            try:
                df.index = df.index.astype(index_dtype)
            except (TypeError, ValueError):
                pass
        for col in columns:
            # 数値の列名で保存したファイルは、columns には数値、data のキーには文字列で入っている
            col_data = data.get(col, data.get(column_key(col), []))
            dtype_str = dtypes.get(col, dtypes.get(column_key(col)))
            marks = value_types.get(column_key(col))
            if marks:
                # 型を任せると、日付だけの列が日付型に、欠測だけの列が数値に変わる
                series = pd.Series(decode_cells(col_data, marks), index=df.index, dtype=object)
            elif dtype_str and dtype_str.startswith('datetime64'):
                series = Dataset._dates_from_text(col_data, dtype_str, df.index)
            else:
                series = pd.Series(col_data, index=df.index)
            if dtype_str and not dtype_str.startswith('datetime64'):
                try:
                    series = series.astype(dtype_str)
                except (TypeError, ValueError):
                    pass
            # 数値の列名のまま足していくと、pandas が 1.5 の後の 2 を 2.0 にするので、文字列にしてから入れる
            df[column_key(col)] = series
        if columns:
            df = df[[column_key(col) for col in columns]]
        return df

    def __getstate__(self) -> dict[str, Any]:
        """artist は描くたびに作り直す Figure への参照なので保存しない。"""
        state = self.__dict__.copy()
        state['artist'] = None
        for cache_key in ('_visible_df_cache', '_visible_df_cache_version', '_version',
                          '_z_grid_cache', '_z_grid_cache_key', '_fingerprint_cache'):
            state.pop(cache_key, None)
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        # 状態に無いフィールドは既定値で補う(copy.deepcopy もここを通る)
        for f in fields(self):
            if f.name not in self.__dict__:
                if f.default is not MISSING:
                    self.__dict__[f.name] = f.default
                elif f.default_factory is not MISSING:
                    self.__dict__[f.name] = f.default_factory()
        # from_dict と同じ読み替え
        if self.__dict__.get('plot_type') == 'Waterfall':
            self.__dict__['plot_type'] = 'Line'
            self.__dict__['waterfall_enabled'] = True


def legend_text(dataset: Any) -> str:
    """凡例に出す文字。凡例に出さないなら、matplotlib が凡例から外す "_nolegend_"。描画とスクリプトの書き出しで共有する。"""
    if getattr(dataset, 'hide_from_legend', False):
        return "_nolegend_"
    return getattr(dataset, 'legend_label', "") or dataset.name
