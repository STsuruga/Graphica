"""サブプロットの数と並び(行数・列数・自由配置・軸の共有)の変更と、その Undo。

減らしたサブプロットの設定は捨てずに取っておき、元に戻したとき・手で増やしたときに使う。
"""
import copy
from dataclasses import dataclass, field

from graphica.core.commands import ChangeSubplotLayoutCommand


@dataclass(frozen=True)
class LayoutShape:
    rows: int
    cols: int
    mode: str
    share_x: bool
    share_y: bool
    # 軸の設定の数(自由配置では行数×列数と関係なく、これがサブプロットの数になる)
    count: int
    active: int


@dataclass
class Kept:
    """減らしたサブプロットの設定(番号ごと)と、移したデータセットの (移した先, 元の描画先)(ID ごと)。"""
    settings: dict = field(default_factory=dict)
    targets: dict = field(default_factory=dict)


class SubplotLayout:
    def __init__(self, app):
        self._app = app
        # 手で行数・列数を減らした分。次に増やしたときに戻す。ファイルには保存しない
        self._kept = Kept()

    def forget_kept(self):
        """別のプロジェクトを開いたとき。"""
        self._kept = Kept()

    def shape(self):
        project = self._app.project
        return LayoutShape(project.layout_rows, project.layout_cols, project.layout_mode, project.share_x_axis,
                           project.share_y_axis, len(project.all_plot_settings), project.active_axis_index)

    def new_settings(self):
        """新しいサブプロットの設定。今の軸の設定をもとにする。"""
        settings = self._app._gather_settings_from_ui()
        # データに付いているものは引き継がない
        settings['annotations'] = []
        settings['legend_order'] = []
        settings['waterfall_gaps'] = []
        return copy.deepcopy(settings)

    def fit_to_grid(self):
        """軸の設定の数を行数×列数に合わせ、減らした分を返す。増えた分は、手で減らした分が残っていればそれを戻す。"""
        project = self._app.project
        total = self._app.subplot_rows_spinbox.value() * self._app.subplot_cols_spinbox.value()
        taken = self._resize(total, self._kept)
        if project.active_axis_index >= total:
            project.active_axis_index = 0
        return taken

    def remove_last(self):
        """最後のサブプロットを消し、その分を返す。"""
        taken = self._resize(len(self._app.project.all_plot_settings) - 1, Kept())
        # 自由配置で消したものは、次の追加では戻さない
        self._kept = Kept()
        return taken

    def record(self, before, description, taken=None):
        """before(変える前の shape())からの変更を Undo に積む。taken は減らした分。"""
        after = self.shape()
        if after != before:
            self._app.undo_stack.push(
                ChangeSubplotLayoutCommand(self._switch, before, after, taken or Kept(), description))

    def _resize(self, total, kept):
        project = self._app.project
        settings_list = list(project.all_plot_settings)
        taken = Kept(settings={index: settings_list[index] for index in range(total, len(settings_list))})
        if len(settings_list) < total:
            fresh = self.new_settings()
            for index in range(len(settings_list), total):
                settings_list.append(copy.deepcopy(kept.settings.get(index, fresh)))
        project.all_plot_settings = settings_list[:total]

        # 無くなったサブプロットのデータはどこにも描かれず、書き出しにも入らないので、最後のサブプロットに移す
        for dataset in project.datasets:
            moved_to, original = kept.targets.get(dataset.dataset_id, (None, None))
            if moved_to != dataset.subplot_target:
                original = dataset.subplot_target
            dataset.subplot_target = min(original, total - 1)
            if dataset.subplot_target != original:
                taken.targets[dataset.dataset_id] = (dataset.subplot_target, original)
        self._kept = Kept({**self._kept.settings, **taken.settings}, dict(taken.targets))
        return taken

    def _switch(self, shape, kept):
        """Undo・Redo。配置を shape にして、減らした分を返す。"""
        from graphica.gui.project_files import show_layout_of_the_project
        app, project = self._app, self._app.project
        project.layout_rows, project.layout_cols, project.layout_mode = shape.rows, shape.cols, shape.mode
        project.share_x_axis, project.share_y_axis = shape.share_x, shape.share_y
        taken = self._resize(shape.count, kept)
        project.active_axis_index = shape.active
        show_layout_of_the_project(app)
        app.mouse_tools['layout_edit'].forget_missing_selection()
        app.property_panel.update_ui_state()
        app.redraw()
        app.mouse_tools['layout_edit']._sync_free_layout_position_controls()
        return taken
