import copy
import logging
import time
from typing import TYPE_CHECKING, Any, Callable

import pandas as pd
from PySide6.QtGui import QUndoCommand

from graphica.core.bar_layout import as_new_bar

if TYPE_CHECKING:
    from graphica.core.dataset import Dataset
    from graphica.models.project import ProjectModel

logger = logging.getLogger(__name__)


# コマンドは Dataset の公開メソッドだけを呼び、GUI を知らない。表の描き直しと通知は
# DataEditorDialog が QUndoStack.indexChanged で行う。

class EditCellCommand(QUndoCommand):
    def __init__(self, dataset: "Dataset", row_idx: Any, col_name: str, old_value: Any, new_value: Any,
                 description: str = "セル編集") -> None:
        """row_idx は dataset.df の index ラベル。"""
        super().__init__(description)
        self.dataset = dataset
        self.row_idx = row_idx
        self.col_name = col_name
        self.old_value = old_value
        self.new_value = new_value
        # 列の型が変わる編集(整数の列に小数など)では、値だけ戻しても型と桁の多い整数が元に戻らない
        self._old_column: Any = None

    def redo(self) -> None:
        column = self.dataset.df[self.col_name]
        old_column = None if column.dtype == object else column.copy()
        self.dataset.set_cell(self.row_idx, self.col_name, self.new_value)
        changed = old_column is not None and self.dataset.df[self.col_name].dtype != old_column.dtype
        self._old_column = old_column if changed else None

    def undo(self) -> None:
        if self._old_column is not None:
            self.dataset.replace_column(self.col_name, self._old_column)
        else:
            self.dataset.set_cell(self.row_idx, self.col_name, self.old_value)


class AddRowCommand(QUndoCommand):
    def __init__(self, dataset: "Dataset", description: str = "行追加") -> None:
        super().__init__(description)
        self.dataset = dataset

    def redo(self) -> None:
        self.dataset.add_row()

    def undo(self) -> None:
        self.dataset.delete_last_row()


class DeleteRowsCommand(QUndoCommand):
    def __init__(self, dataset: "Dataset", row_indices: list[Any], deleted_data: Any, description: str = "行削除") -> None:
        """row_indices は df の index ラベル、deleted_data は Undo 用の消した行。"""
        super().__init__(description)
        self.dataset = dataset
        self.row_indices = row_indices
        self.deleted_data = deleted_data

    def redo(self) -> None:
        self.dataset.delete_rows(self.row_indices)

    def undo(self) -> None:
        self.dataset.restore_rows(self.deleted_data)


class AddColumnCommand(QUndoCommand):
    def __init__(self, dataset: "Dataset", col_name: str, description: str = "列追加") -> None:
        super().__init__(description)
        self.dataset = dataset
        self.col_name = col_name

    def redo(self) -> None:
        self.dataset.add_column(self.col_name)

    def undo(self) -> None:
        # 足した後にその列を X/Y にされていたら、消すと描画が壊れるので取り消さない
        if self.dataset.is_column_in_use(self.col_name):
            logger.warning("Undo不可: 列 '%s' はプロットに使用されています。", self.col_name)
            self.setObsolete(True)
            return
        self.dataset.remove_column(self.col_name)


class DeleteColumnCommand(QUndoCommand):
    def __init__(self, dataset: "Dataset", col_name: str, deleted_column_data: Any, description: str = "列削除") -> None:
        super().__init__(description)
        self.dataset = dataset
        self.col_name = col_name
        self.deleted_column_data = deleted_column_data

    def redo(self) -> None:
        # 取り消し → 列を X/Y に設定 → やり直し、の順でも壊れないよう、ここでも確かめる
        if self.dataset.is_column_in_use(self.col_name):
            logger.warning("Redo不可: 列 '%s' はプロットに使用されています。", self.col_name)
            self.setObsolete(True)
            return
        self.dataset.remove_column(self.col_name)

    def undo(self) -> None:
        self.dataset.restore_column(self.col_name, self.deleted_column_data)


class RenameColumnCommand(QUndoCommand):
    """X/Y などの参照は Dataset.rename_column が新しい名前に付け替える。"""
    def __init__(self, dataset: "Dataset", old_name: str, new_name: str, description: str = "列名の変更") -> None:
        super().__init__(description)
        self.dataset = dataset
        self.old_name = old_name
        self.new_name = new_name

    def redo(self) -> None:
        self.dataset.rename_column(self.old_name, self.new_name)

    def undo(self) -> None:
        self.dataset.rename_column(self.new_name, self.old_name)


class SetColumnsCommand(QUndoCommand):
    """列をまとめて書き込む(列の計算など)。同じ名前の列があれば上書きし、取り消しで型ごと戻す。"""
    def __init__(self, dataset: "Dataset", columns: dict[str, Any], description: str,
                 on_applied: Callable[[], Any] | None = None) -> None:
        """columns は {列名: 値}。長さが合わないなど、書き込めない値ならここで例外になる。
        on_applied はタブの Undo で積むときの描き直し(データエディタでは要らない)。"""
        super().__init__(description)
        self.dataset = dataset
        table = pd.DataFrame(index=dataset.df.index)
        for name, values in columns.items():
            table[name] = values
        self.new_columns = {name: table[name] for name in columns}
        self.old_columns = {name: dataset.df[name].copy() for name in columns if name in dataset.df.columns}
        self.on_applied = on_applied

    def redo(self) -> None:
        for name, values in self.new_columns.items():
            self.dataset.replace_column(name, values.copy())
        self._applied()

    def undo(self) -> None:
        for name in self.new_columns:
            if name in self.old_columns:
                self.dataset.replace_column(name, self.old_columns[name].copy())
            elif self.dataset.is_column_in_use(name):
                # 足した後にその列を X/Y にされていたら、消すと描画が壊れるので残す
                logger.warning("Undo不可: 列 '%s' はプロットに使用されています。", name)
                self.setObsolete(True)
            else:
                self.dataset.remove_column(name)
        self._applied()

    def _applied(self) -> None:
        if self.on_applied is not None:
            self.on_applied()


class SetDatasetPropertiesCommand(QUndoCommand):
    """Dataset の属性(色、線種、名前、描画先など)をまとめて変える。"""
    def __init__(self, dataset: "Dataset", old_values: dict[str, Any], new_values: dict[str, Any],
                 on_applied: Callable[[], Any], description: str = "プロパティ変更") -> None:
        """old_values / new_values は {属性名: 値}。on_applied は適用後の再描画など(GUI 側の仕事)。"""
        super().__init__(description)
        self.dataset = dataset
        self.old_values, self.new_values = as_new_bar(dataset, old_values, new_values)
        self.on_applied = on_applied

    def redo(self) -> None:
        for attr, value in self.new_values.items():
            setattr(self.dataset, attr, value)
        self.on_applied()

    def undo(self) -> None:
        for attr, value in self.old_values.items():
            setattr(self.dataset, attr, value)
        self.on_applied()


class ChangeLookCommand(QUndoCommand):
    """複数の軸の設定とデータセットの属性を1回分で変える。渡されたキーだけを書き換え、ほかの設定には触れない
    (軸の設定にはほかの操作の値も入っているので、丸ごと戻すとそれまで消える)。"""
    def __init__(self, project: "ProjectModel", axis_changes: list[tuple[int, dict[str, Any], dict[str, Any]]],
                 dataset_changes: "list[tuple[Dataset, dict[str, Any], dict[str, Any]]]",
                 on_applied: Callable[[], Any], description: str) -> None:
        """axis_changes は (軸の番号, 元の値, 新しい値)、dataset_changes は (データセット, 元の値, 新しい値) のリスト。"""
        super().__init__(description)
        self.project = project
        self.axis_changes = axis_changes
        self.dataset_changes = [(dataset, *as_new_bar(dataset, old, new)) for dataset, old, new in dataset_changes]
        self.on_applied = on_applied

    def _apply(self, which: int) -> None:
        for index, *axis_values in self.axis_changes:
            # サブプロットを減らす操作は Undo に入らないので、もう無い軸がありうる
            if index < len(self.project.all_plot_settings):
                self.project.all_plot_settings[index].update(copy.deepcopy(axis_values[which]))
        for dataset, *dataset_values in self.dataset_changes:
            for attr, value in dataset_values[which].items():
                setattr(dataset, attr, value)
        self.on_applied()

    def redo(self) -> None:
        self._apply(1)

    def undo(self) -> None:
        self._apply(0)


class EditAxisSettingsCommand(ChangeLookCommand):
    """画面の欄・ドラッグ・テンプレートで変えた軸の設定(と、一緒に変わったデータセットの属性)。値は積む前に入っているので、最初の redo は何もしない。

    同じ欄を続けて変えた分(スピンボックスの連打)と、1つの操作から続けて起きた変更は、1回分にまとめる。
    """
    MERGE_SECONDS = 1.0
    COMMAND_ID = 1

    def __init__(self, project: "ProjectModel", axis_changes: list[tuple[int, dict[str, Any], dict[str, Any]]],
                 on_applied: Callable[[], Any], description: str, follows: str | None = None,
                 dataset_changes: "list[tuple[Dataset, dict[str, Any], dict[str, Any]]] | None" = None) -> None:
        """follows は、このキーを変えた直前のコマンドの続きのとき、そのキーの名前。"""
        super().__init__(project, copy.deepcopy(axis_changes), dataset_changes or [], on_applied, description)
        self.follows = follows
        self.changed_at = time.monotonic()
        self._pushed = False

    def redo(self) -> None:
        if self._pushed:
            super().redo()
        self._pushed = True

    def id(self) -> int:
        return self.COMMAND_ID

    def mergeWith(self, other: QUndoCommand) -> bool:
        if not isinstance(other, EditAxisSettingsCommand) or len(self.axis_changes) != 1 or len(other.axis_changes) != 1:
            return False
        if self.dataset_changes or other.dataset_changes:
            return False
        (index, old, new), (other_index, other_old, other_new) = self.axis_changes[0], other.axis_changes[0]
        same_fields = set(other_new) <= set(new) and other.changed_at - self.changed_at < self.MERGE_SECONDS
        if index != other_index or not (same_fields or other.follows in new):
            return False
        old = {**other_old, **old}
        new = {**new, **other_new}
        self.axis_changes = [(index, old, new)]
        self.changed_at = other.changed_at
        if old == new:
            self.setObsolete(True)
        return True


class ChangeSubplotLayoutCommand(QUndoCommand):
    """サブプロットの数と並びを変える。変更は積む前に済んでいるので、最初の redo は何もしない。"""
    def __init__(self, switch: Callable[[Any, Any], Any], old: Any, new: Any, kept: Any, description: str) -> None:
        """switch(配置, 取っておいたもの) は配置を切り替え、そのとき減らしたものを返す(GUI 側の仕事)。"""
        super().__init__(description)
        self.switch = switch
        self.old = old
        self.new = new
        self.kept = kept
        self._pushed = False

    def redo(self) -> None:
        if self._pushed:
            self.kept = self.switch(self.new, self.kept)
        self._pushed = True

    def undo(self) -> None:
        self.kept = self.switch(self.old, self.kept)


class SetMaskedRowsCommand(QUndoCommand):
    """行のマスクをまとめて切り替える。"""
    def __init__(self, dataset: "Dataset", old_masked_indices: list[Any], new_masked_indices: list[Any],
                 description: str = "行の除外/解除", on_applied: Callable[[], Any] | None = None) -> None:
        """マスクする行は df の index ラベルのリスト。on_applied はタブの Undo で積むときの描き直し
        (データエディタは自分の Undo の通知で描き直すので要らない)。"""
        super().__init__(description)
        self.dataset = dataset
        self.old_masked_indices = list(old_masked_indices)
        self.new_masked_indices = list(new_masked_indices)
        self.on_applied = on_applied

    def redo(self) -> None:
        self.dataset.masked_row_indices = list(self.new_masked_indices)
        if self.on_applied is not None:
            self.on_applied()

    def undo(self) -> None:
        self.dataset.masked_row_indices = list(self.old_masked_indices)
        if self.on_applied is not None:
            self.on_applied()


class SetAnnotationsCommand(QUndoCommand):
    """1つの軸の注釈のリストを丸ごと置き換える(追加も削除もこれ)。"""
    def __init__(self, project: "ProjectModel", axis_index: int, old_annotations: list[dict[str, Any]],
                 new_annotations: list[dict[str, Any]], on_applied: Callable[[], Any],
                 description: str = "注釈の変更") -> None:
        super().__init__(description)
        self.project = project
        self.axis_index = axis_index
        self.old_annotations = list(old_annotations)
        self.new_annotations = list(new_annotations)
        self.on_applied = on_applied

    def redo(self) -> None:
        self.project.all_plot_settings[self.axis_index]['annotations'] = list(self.new_annotations)
        self.on_applied()

    def undo(self) -> None:
        self.project.all_plot_settings[self.axis_index]['annotations'] = list(self.old_annotations)
        self.on_applied()


class AddDatasetCommand(QUndoCommand):
    """データセットを1つ追加する(プラグインの処理と解析の結果用)。

    追加にはツリーの項目(フォルダの中の位置)が伴うので、追加と削除の処理そのものを GUI から受け取る。
    """
    def __init__(self, add_callback: Callable[[], Any], remove_callback: Callable[[], Any],
                 description: str = "データセットの追加") -> None:
        """remove_callback は、直前に add_callback が足したものを取り除く。"""
        super().__init__(description)
        self.add_callback = add_callback
        self.remove_callback = remove_callback

    def redo(self) -> None:
        self.add_callback()

    def undo(self) -> None:
        self.remove_callback()


class DeferRedrawCommand(QUndoCommand):
    """マクロの最初(opening=True)と最後に置き、間の描き直しを最後の1回にまとめる。

    Qt はマクロを Undo するとき子を逆順に流すので、Undo では最後のものが遅らせ始め、最初のものが描く。
    """
    def __init__(self, begin_deferring: Callable[[], Any], end_deferring: Callable[[], Any],
                 opening: bool) -> None:
        super().__init__("描き直しをまとめる")
        self.begin_deferring = begin_deferring
        self.end_deferring = end_deferring
        self.opening = opening

    def redo(self) -> None:
        (self.begin_deferring if self.opening else self.end_deferring)()

    def undo(self) -> None:
        (self.end_deferring if self.opening else self.begin_deferring)()


class RemoveDatasetCommand(QUndoCommand):
    """データセットやフォルダの削除。

    元の親フォルダの元の位置へ戻す必要があるので、削除と復元の処理そのものを GUI から受け取る。
    """
    def __init__(self, remove_callback: Callable[[], Any], restore_callback: Callable[[], Any],
                 description: str = "データセットの削除") -> None:
        """restore_callback は、datasets の順とツリーの親・位置の両方を元に戻す。"""
        super().__init__(description)
        self.remove_callback = remove_callback
        self.restore_callback = restore_callback

    def redo(self) -> None:
        self.remove_callback()

    def undo(self) -> None:
        self.restore_callback()


class ReorderDatasetsCommand(QUndoCommand):
    """project.datasets の並び(描画の順と重なり)を変える。"""
    def __init__(self, project: "ProjectModel", old_order: "list[Dataset]", new_order: "list[Dataset]",
                 on_applied: Callable[[], Any], description: str = "データセットの並べ替え") -> None:
        """on_applied は一覧の同期と再描画。"""
        super().__init__(description)
        self.project = project
        self.old_order = list(old_order)
        self.new_order = list(new_order)
        self.on_applied = on_applied

    def _arrange(self, order: "list[Dataset]") -> None:
        """並べ替えたものどうしの順だけを変える。読み込みは Undo に載らないので、後から増えたものはその場に残す。"""
        current = self.project.datasets
        present = {id(ds) for ds in current}
        arranged = [ds for ds in order if id(ds) in present]
        moved = {id(ds) for ds in arranged}
        following = iter(arranged)
        self.project.datasets = [next(following) if id(ds) in moved else ds for ds in current]

    def redo(self) -> None:
        self._arrange(self.new_order)
        self.on_applied()

    def undo(self) -> None:
        self._arrange(self.old_order)
        self.on_applied()
