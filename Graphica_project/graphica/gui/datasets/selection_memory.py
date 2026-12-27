"""データセットを足す・消すコマンドを取り消す・やり直すときの、一覧の選択。

行が増減すると、選ばれていた行が無くなったり、足した行だけが選ばれたりする。取り消したら実行する前の選択へ、
やり直したら実行した直後の選択へ戻す。使う人がその後に選び直していれば、そちらを優先する。
"""


class SelectionMemory:
    """コマンド1つ分。do() と undo() に、行を足し引きする処理を渡す。"""

    def __init__(self, order):
        self._order = order
        self._before = None  # 実行する前の選択
        self._after = None  # 実行した直後の選択
        self._left = None  # このコマンドが最後に動いた後の選択。今と違えば、使う人かほかのコマンドが変えた
        self._cleared = False  # 使う人が選択を全部外した

    def do(self, step):
        now = self._order.selection()
        if self._after is None:
            self._before = now
            step()
            self._after = self._order.selection()
        else:
            self._notice_a_change(now)
            step()
            self._select_or_keep(self._after, now)
        self._left = self._order.selection()

    def undo(self, step):
        now = self._order.selection()
        chosen_since = self._notice_a_change(now)
        step()
        if chosen_since:
            self._select_or_keep(now, self._before)
        else:
            self._select_or_keep(self._before, now)
        self._left = self._order.selection()

    def _notice_a_change(self, now):
        changed = now != self._left
        if changed:
            self._cleared = not now.targets
        return changed

    def _select_or_keep(self, wanted, otherwise):
        """wanted の行が1つも残っていなければ otherwise。どちらも無ければ、ほかの行は選ばず選択なしにする。"""
        if self._cleared:
            self._order.select(())
        elif not self._order.select(wanted.targets, wanted.current):
            self._order.select(otherwise.targets, otherwise.current)
