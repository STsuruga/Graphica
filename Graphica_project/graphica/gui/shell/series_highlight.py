"""データセットの一覧の行に触れている間、グラフのその系列だけを浮かせる。

図は描き直さない。キャンバスの上に薄い幕をかけ、その系列だけの絵(rendering/series_picture.py)を重ねる。
幕と絵は画面の部品なので、保存・コピー・プレビューには写らず、プロジェクトも変わらない。
"""
import logging
import math
from collections import OrderedDict

from matplotlib.backends.backend_agg import RendererAgg
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from graphica.gui import motion
from graphica.gui.datasets.order import item_dataset
from graphica.gui.rendering import series_picture

logger = logging.getLogger(__name__)

# 通り過ぎただけでは出さない
HOVER_DELAY_MS = 100
FADE_MS = 180
VEIL_OPACITY = 0.8
# 使い回す絵の数(一覧を行き来する間のもの)
KEPT_PICTURES = 12


class HighlightOverlay(QWidget):
    """キャンバスに重ねる幕と絵。マウスは下のキャンバスに通す。"""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._veils = []        # [(QRectF, QColor), ...]
        self._veil = 0.0
        self._layers = []       # [[絵, 左上, 濃さ], ...]。後ろのものが今の系列、前は消えていく系列
        self.hide()

    def fade_to(self, picture, position, veils):
        """今の絵から picture へ替える。None なら幕ごと消す。"""
        if picture is None and self.isHidden():
            return
        motion.stop(self, "_motion_highlight")
        leaving = [layer for layer in self._layers if layer[2] > 0]
        starts = [layer[2] for layer in leaving]
        entering = [] if picture is None else [[picture, position, 0.0]]
        veil_from, veil_to = self._veil, 0.0 if picture is None else 1.0
        self._layers = leaving + entering
        if picture is not None:
            self._veils = veils
            self.setGeometry(self.parentWidget().rect())
            self.show()
            self.raise_()

        def step(progress):
            self._veil = veil_from + (veil_to - veil_from) * progress
            for layer, start in zip(leaving, starts):
                layer[2] = start * (1.0 - progress)
            for layer in entering:
                layer[2] = progress
            self.update()

        def finish():
            self._layers = entering
            if picture is None:
                self.hide()

        motion.animate_value(self, "_motion_highlight", 0.0, 1.0, step, finish, FADE_MS)

    def drop(self):
        """すぐ消す(下の図が変わったとき)。"""
        motion.stop(self, "_motion_highlight")
        self._layers = []
        self._veil = 0.0
        self.hide()

    def paintEvent(self, event):
        painter = QPainter(self)
        for rect, color in self._veils:
            veil = QColor(color)
            veil.setAlphaF(VEIL_OPACITY * self._veil)
            painter.fillRect(rect, veil)
        for picture, position, opacity in self._layers:
            painter.setOpacity(opacity)
            painter.drawPixmap(position, picture)
        painter.end()


class SeriesHighlight(QObject):
    """一覧の上のマウスを見て、幕を出し入れする。タブに1つ。"""

    def __init__(self, app):
        super().__init__(app)
        self._app = app
        self._canvas = app.canvas
        self._tree = app.ui.dataset_list_widget
        self._overlay = None
        self._mouse_at = None       # 一覧の中の位置。外に出たら None
        self._item_under_mouse = None
        self._shown = None          # 浮かせている系列の id
        self._pictures = OrderedDict()
        self._renderer = None
        self._draw_count = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(HOVER_DELAY_MS)
        self._timer.timeout.connect(self._show_for_row)
        self._tree.setMouseTracking(True)
        self._tree.viewport().installEventFilter(self)
        self._canvas.mpl_connect('draw_event', self._on_canvas_drawn)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.MouseMove:
            if event.buttons() == Qt.MouseButton.NoButton:
                self._follow(event.position().toPoint())
            else:
                self.stop()
        elif kind in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.DragEnter):
            self.stop()
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.RightButton:
            self.stop()
        elif kind == QEvent.Type.Wheel:
            # 一覧が動いた後に、マウスの下に来た行を見る
            QTimer.singleShot(0, self, self._follow_again)
        return super().eventFilter(watched, event)

    def _follow_again(self):
        if self._mouse_at is not None:
            self._follow(self._mouse_at)

    def _follow(self, position):
        self._mouse_at = position
        item = self._tree.itemAt(position)
        if item is self._item_under_mouse:
            return
        self._item_under_mouse = item
        if item is None:
            self._timer.stop()
            self._fade_out()
        else:
            self._timer.start()

    def stop(self):
        """マウスが一覧から離れた・ドラッグを始めた。"""
        self._mouse_at = None
        self._item_under_mouse = None
        self._timer.stop()
        self._fade_out()

    def shown_dataset_ids(self):
        return self._shown

    def _on_canvas_drawn(self, _event):
        """図が変わったので絵を捨てる。まだ行に触れていれば、描き直した図の上に出し直す。"""
        self._draw_count += 1
        self._pictures.clear()
        self._shown = None
        if self._overlay is not None:
            self._overlay.drop()
        self._item_under_mouse = None
        if self._mouse_at is not None:
            self._timer.start()

    # --- 出す・消す ---

    def _show_for_row(self):
        item = self._tree.itemAt(self._mouse_at) if self._mouse_at is not None else None
        self._item_under_mouse = item
        datasets = self._datasets_of(item)
        if not datasets or not self._may_show():
            self._fade_out()
            return
        ids = tuple(dataset.dataset_id for dataset in datasets)
        if ids == self._shown:
            return
        picture = self._picture_for(ids, datasets)
        if picture is None:
            self._fade_out()
            return
        if self._overlay is None:
            self._overlay = HighlightOverlay(self._canvas)
        self._shown = ids
        self._overlay.fade_to(*picture, self._veils())

    def _fade_out(self):
        self._shown = None
        if self._overlay is not None:
            self._overlay.fade_to(None, None, None)

    def _datasets_of(self, item):
        """行(フォルダなら中の全部)の、描かれている 1D の系列。ほかに薄くする相手が無ければ空。"""
        if item is None:
            return []
        dataset = item_dataset(item)
        touched = ([dataset] if dataset is not None
                   else [item_dataset(leaf) for leaf in self._app.dataset_order.dataset_items(item)])
        chosen = [ds for ds in touched if ds.visible and ds.data_kind != '2d_grid']
        drawn = sum(1 for ds in self._app.project.datasets if ds.visible)
        return chosen if len(chosen) < drawn else []

    def _may_show(self):
        if (self._app.mouse_tool_manager.active_name() is not None or not self._canvas.isVisible()
                or QApplication.mouseButtons() != Qt.MouseButton.NoButton
                or QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None):
            return False
        if getattr(self._canvas, '_draw_pending', False) or getattr(self._canvas, '_is_drawing', False):
            # 描き終わりの知らせで、もう一度ここに来る
            self._canvas.update()
            return False
        return True

    # --- 絵 ---

    def _picture_for(self, ids, datasets):
        """(絵, 左上)。前に作ったものがあれば使い回す。出せない系列は None を覚えておく。"""
        figure = self._canvas.fig
        ratio = self._canvas.device_pixel_ratio
        # figure.bbox は 426.9999… のような半端な値になり、切り捨てると図と 1 ピクセルずれる
        width, height = self._canvas.get_width_height(physical=True)
        # データ・範囲・見た目が変われば必ず描き直されるので、描いた回数で見分ける
        key = (ids, self._draw_count, width, height, figure.dpi, ratio, self._canvas.dark_mode)
        if key not in self._pictures:
            self._pictures[key] = self._draw_picture(datasets, width, height, figure.dpi, ratio)
            while len(self._pictures) > KEPT_PICTURES:
                self._pictures.popitem(last=False)
        self._pictures.move_to_end(key)
        return self._pictures[key]

    def _draw_picture(self, datasets, width, height, dpi, ratio):
        if self._renderer is None or (self._renderer.width, self._renderer.height, self._renderer.dpi) != (width, height, dpi):
            self._renderer = RendererAgg(width, height, dpi)
        try:
            drawn = series_picture.picture_of(self._canvas, datasets, self._renderer)
        except Exception:
            # プラグインの描いた部品など。浮かせないだけで、グラフはそのまま使える
            logger.exception("一覧で触れた系列だけの絵を描けませんでした。")
            return None
        if drawn is None:
            return None
        rows, columns = drawn.pixels.shape[:2]
        image = QImage(drawn.pixels.data, columns, rows, columns * 4, QImage.Format.Format_RGBA8888)
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        return pixmap, QPointF(drawn.left / ratio, drawn.top / ratio)

    def _veils(self):
        """軸の枠の中(枠線の内側)と、その地の色。目盛りの数字と軸の名前は薄くしない。"""
        figure, ratio = self._canvas.fig, self._canvas.device_pixel_ratio
        height = self._canvas.get_width_height(physical=True)[1]
        veils = []
        for ax in self._canvas.all_axes:
            red, green, blue, alpha = ax.get_facecolor()
            if alpha == 0:
                red, green, blue, alpha = figure.get_facecolor()
            box = ax.bbox
            left, right, top, bottom = (
                _inner_edge(position, ax.spines[side], figure.dpi, inward)
                for side, position, inward in (('left', box.x0, 1), ('right', box.x1, -1),
                                               ('top', height - box.y1, 1), ('bottom', height - box.y0, -1)))
            veils.append((QRectF(left / ratio, top / ratio, (right - left) / ratio, (bottom - top) / ratio),
                          QColor.fromRgbF(red, green, blue)))
        return veils


def _inner_edge(position, spine, dpi, inward):
    """枠線の内側の縁。matplotlib は枠線を画面のピクセルにそろえて描くので、同じ丸め方をする。"""
    width = round(spine.get_linewidth() * dpi / 72) if spine.get_visible() else 0
    # ちょうど半端な位置は計算の誤差でどちらにも丸まるので、内側の方を取る
    center = math.floor(position + inward * 0.01 + 0.5) + (0.5 if width % 2 else 0)
    return center + inward * width / 2
