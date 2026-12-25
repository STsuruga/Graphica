"""決まった行数までで折り返し、入りきらない分を「…」で省くラベル。長さも中身も分からない文字(プラグインの名前や説明)用。"""
import html

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QTextLayout, QTextOption
from PySide6.QtWidgets import QLabel, QSizePolicy


def plain_tooltip(text):
    """文字をそのまま見せるツールチップ(HTML に見える文字も書式として解釈させず、長ければ折り返す)。"""
    return f"<qt>{html.escape(text)}</qt>".replace("\n", "<br>") if text else ""


class ClampedLabel(QLabel):
    """text() は省く前の全文を返す。省いたときだけ全文をツールチップに出す。空白の無い長い文字も途中で折る。"""

    def __init__(self, text="", max_lines=2, parent=None):
        super().__init__(parent)
        self._full_text = ""
        self._max_lines = max_lines
        self._tooltip_note = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setText(text)

    def setText(self, text):
        self._full_text = text or ""
        self._clamp()
        self.updateGeometry()

    def set_tooltip_note(self, text):
        """省いていなくてもツールチップに出す文。"""
        self._tooltip_note = text
        self._clamp()

    def text(self):
        return self._full_text

    def shown_text(self):
        return super().text()

    def sizeHint(self):
        return QSize(0, super().sizeHint().height())

    def minimumSizeHint(self):
        return QSize(0, super().sizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._clamp()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._clamp()

    def _clamp(self):
        width = self.contentsRect().width()
        lines, cut = self._break_lines(width) if width > 0 else ([self._full_text], False)
        shown = "\n".join(lines)
        if shown != super().text():
            super().setText(shown)
        super().setToolTip(plain_tooltip("\n".join(
            text for text in (self._full_text if cut else "", self._tooltip_note) if text)))

    def _break_lines(self, width):
        """(折った行, 省いたか)。元の文の改行も残す。"""
        result = []
        paragraphs = self._full_text.split("\n")
        for index, paragraph in enumerate(paragraphs):
            layout = QTextLayout(paragraph, self.font())
            option = QTextOption()
            option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            layout.setTextOption(option)
            layout.beginLayout()
            start = 0
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(width)
                rest_follows = (line.textStart() + line.textLength() < len(paragraph)
                                or index < len(paragraphs) - 1)
                if len(result) == self._max_lines - 1 and rest_follows:
                    layout.endLayout()
                    rest = " ".join([paragraph[start:]] + paragraphs[index + 1:])
                    result.append(self.fontMetrics().elidedText(rest, Qt.TextElideMode.ElideRight, width))
                    return result, result[-1] != rest
                start = line.textStart() + line.textLength()
                result.append(paragraph[line.textStart():start].rstrip())
            layout.endLayout()
            if not paragraph:
                result.append("")
        return result, False
