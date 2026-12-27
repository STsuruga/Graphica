"""データセットの並び。描画の順(project.datasets)・一覧のツリー・保存用のフォルダ構造(dataset_group_tree)の 3 つと、
それらを合わせる規則をここに集める。

今の規則(変えるときはここだけ):
- 追加はツリーでは指定したフォルダの末尾。描画順は、最上位なら末尾、フォルダの中ならツリーで直前にあるデータセットの
  すぐ後(一覧と描画の重なりをそろえる。K-18)。保存済みの並びは変えないので、開いたプロジェクトの見た目は変わらない。
- ドラッグの並べ替えのあとでだけ、描画順をツリーの順(深さ優先)に合わせる。同じフォルダの中の並べ替えだけ Undo できる。
- 保存用のフォルダ構造は保存・比較の直前にツリーから作り、読み込みではそこからツリーを作り直す。
- 削除の Undo は、消したものだけを元の位置に差し込む。間に読み込んだデータセットには触らない。
"""
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QTreeWidgetItem

_DATASET_ROLE = Qt.ItemDataRole.UserRole


def item_dataset(item):
    """ツリーの項目のデータセット。フォルダなら None。"""
    return item.data(0, _DATASET_ROLE)


def _target_of(item):
    """選択を覚えておくときの印。データセットの行はデータセット、フォルダは項目そのもの。"""
    dataset = item_dataset(item)
    return item if dataset is None else dataset


class Selection:
    """選ばれている行と、その中で操作の対象になるもの。Dataset の == は使えないので、同一性で比べる。"""

    def __init__(self, targets, current):
        self.targets = targets
        self.current = current

    def __eq__(self, other):
        return (isinstance(other, Selection) and self.current is other.current
                and {id(t) for t in self.targets} == {id(t) for t in other.targets})

    __hash__ = None


class DatasetOrder:

    def __init__(self, project, tree, make_dataset_item):
        # ツリーは組み立ての途中で差し替わるので、使うたびに取り出す
        self._project = project
        self._tree = tree
        self._make_dataset_item = make_dataset_item

    @property
    def tree(self):
        return self._tree()

    @property
    def datasets(self):
        return self._project.datasets

    # --- 探す ---

    def find_row(self, dataset):
        """描画順の位置。Dataset の == は DataFrame を比べて例外になるので、同一性(is)で探す。"""
        for i, ds in enumerate(self._project.datasets):
            if ds is dataset:
                return i
        return -1

    def dataset_items(self, parent_item=None):
        """データセットの葉を表示順(深さ優先)に返す。"""
        items = []
        source = self.tree.invisibleRootItem() if parent_item is None else parent_item
        for i in range(source.childCount()):
            child = source.child(i)
            if item_dataset(child) is not None:
                items.append(child)
            else:
                items.extend(self.dataset_items(child))
        return items

    def item_for(self, dataset):
        for item in self.dataset_items():
            if item_dataset(item) is dataset:
                return item
        return None

    def selected_current_item(self):
        """操作の対象の項目。今の項目が選ばれていればそれ、違えば選んでいる最初の項目、無ければ None。

        Ctrl+クリックで選択を外した行にも Qt の今の項目は残るので、currentItem() をそのまま対象にしない。
        検索で隠れた項目は selectedItems() に入らない。
        """
        selected = self.tree.selectedItems()
        current = self.tree.currentItem()
        if any(item is current for item in selected):
            return current
        return selected[0] if selected else None

    def current_dataset(self):
        """操作の対象のデータセット。フォルダと一緒に選ばれていれば、選んでいる最初のデータセット。"""
        item = self.selected_current_item()
        dataset = item_dataset(item) if item is not None else None
        return dataset if dataset is not None else next(iter(self.selected_datasets()), None)

    def selected_datasets(self):
        return [ds for item in self.tree.selectedItems() if (ds := item_dataset(item)) is not None]

    def selection(self):
        """今の選択(Selection)。後で select() に渡せる。"""
        current = self.selected_current_item()
        return Selection([_target_of(item) for item in self.tree.selectedItems()],
                         _target_of(current) if current is not None else None)

    def select(self, targets, current=None):
        """targets のうち今ある行だけを選び、1つでも選べたら True。current は、その中で操作の対象にするもの。

        選択の通知は出さないので、呼んだ側が欄を合わせる。Ctrl+Z の間は Ctrl が押されていて setCurrentItem() だけでは
        選択が変わらないので、選択と今の項目を分けて決める。
        """
        leaves = {id(item_dataset(leaf)): leaf for leaf in self.dataset_items()}
        items = {}
        for target in targets:
            # 足した行の項目はやり直すたびに作り直されるので、データセットから引く
            item = target if isinstance(target, QTreeWidgetItem) else leaves.get(id(target))
            if item is not None and item.treeWidget() is not None:
                items[id(target)] = item
        tree = self.tree
        tree.blockSignals(True)
        try:
            tree.clearSelection()
            for item in items.values():
                item.setSelected(True)
            if items:
                tree.setCurrentItem(items.get(id(current)) or next(iter(items.values())), 0,
                                    QItemSelectionModel.SelectionFlag.NoUpdate)
        finally:
            tree.blockSignals(False)
        return bool(items)

    def select_neighbour(self):
        """消した行の隣(Qt が今の項目にしたもの)を選ぶ。続けてそのまま操作できるように。"""
        neighbour = self.tree.currentItem()
        if neighbour is not None:
            self.select([_target_of(neighbour)])

    def target_folder(self):
        """選択中の項目がフォルダならそれ(新しいデータセットをその中に入れる)。"""
        item = self.selected_current_item()
        return item if item is not None and item_dataset(item) is None else None

    @staticmethod
    def top_level_items(items):
        """ほかの選択項目の子孫でないものだけ(フォルダと中身が両方選ばれていても二重に扱わないため)。"""
        item_ids = {id(it) for it in items}
        result = []
        for item in items:
            ancestor = item.parent()
            while ancestor is not None and id(ancestor) not in item_ids:
                ancestor = ancestor.parent()
            if ancestor is None:
                result.append(item)
        return result

    # --- 足す ---

    def append(self, dataset, parent_folder=None):
        """ツリーのフォルダの末尾と、それに合う描画順の位置に足す。"""
        item = self._make_dataset_item(dataset, parent_folder)
        position = len(self._project.datasets) if parent_folder is None else self._draw_position_for(item)
        self._project.datasets.insert(position, dataset)
        return item

    def _draw_position_for(self, item):
        """ツリーで直前にあるデータセットの描画順のすぐ後。前に無ければ直後のものの前、どちらも無ければ末尾。"""
        leaves = self.dataset_items()
        index = next(i for i, leaf in enumerate(leaves) if leaf is item)
        for leaf in reversed(leaves[:index]):
            row = self.find_row(item_dataset(leaf))
            if row != -1:
                return row + 1
        for leaf in leaves[index + 1:]:
            row = self.find_row(item_dataset(leaf))
            if row != -1:
                return row
        return len(self._project.datasets)

    def add_folder(self, name, parent_item=None):
        item = QTreeWidgetItem([name])
        item.setData(0, _DATASET_ROLE, None)
        if parent_item is not None:
            parent_item.addChild(item)
        else:
            self.tree.addTopLevelItem(item)
        item.setExpanded(True)
        return item

    def detach_item(self, item):
        """ツリーから外す(親の子か最上位かで外し方が違う)。"""
        parent = item.parent()
        if parent is not None:
            parent.removeChild(item)
        else:
            index = self.tree.indexOfTopLevelItem(item)
            if index != -1:
                self.tree.takeTopLevelItem(index)

    def remove_added(self, dataset):
        """append() の取り消し。"""
        row = self.find_row(dataset)
        if row != -1:
            del self._project.datasets[row]
        item = self.item_for(dataset)
        if item is not None:
            self.detach_item(item)

    # --- 消す ---

    def _position_of(self, item):
        """(親の項目か None, その中の位置)。"""
        parent = item.parent()
        return parent, (parent.indexOfChild(item) if parent is not None else self.tree.indexOfTopLevelItem(item))

    def _insert_item(self, item, parent, index):
        if parent is not None:
            parent.insertChild(min(index, parent.childCount()), item)
        else:
            self.tree.insertTopLevelItem(min(index, self.tree.topLevelItemCount()), item)

    def removal(self, top_level_items):
        """項目(データセットかフォルダ)を消す手順と戻す手順。消すものが無ければ None。

        読み込みとフォルダの操作は Undo に載らないので、消してから戻すまでと、戻してからやり直すまでの間に、
        データセットが増えたり動いたりしていることがある。位置は消すたびに控え、消していないものには触らない。
        外した項目はこの手順が持ち、同じものを差し戻す。戻り値は (消す手順, 戻す手順, 消えるデータセット)。
        """
        tree = self.tree
        targets = [item for item in top_level_items if self._position_of(item)[1] != -1]
        if not targets:
            return None

        removed_datasets = []
        for item in targets:
            dataset = item_dataset(item)
            if dataset is not None:
                removed_datasets.append(dataset)
            else:
                removed_datasets.extend(item_dataset(leaf) for leaf in self.dataset_items(item))
        removed_ids = {id(ds) for ds in removed_datasets}

        positions = []  # [(項目, 親の項目か None, 位置), ...]
        datasets_before = []

        def remove():
            # 操作中に currentItemChanged が出ないように
            tree.blockSignals(True)
            try:
                for item in targets:
                    if item_dataset(item) is None:
                        self._move_out_all_but(removed_ids, item)
                # フォルダの外へ動かされたものも消す
                leaves = [leaf for leaf in self.dataset_items() if id(item_dataset(leaf)) in removed_ids]
                in_tree = [item for item in targets if self._position_of(item)[1] != -1]
                known = {id(item) for item in in_tree}
                in_tree += [leaf for leaf in leaves if id(leaf) not in known]
                positions[:] = [(item, *self._position_of(item)) for item in self.top_level_items(in_tree)]

                datasets_before[:] = self._project.datasets
                self._project.datasets[:] = [ds for ds in datasets_before if id(ds) not in removed_ids]
                for item, _parent, _index in positions:
                    self.detach_item(item)
            finally:
                tree.blockSignals(False)

        def restore():
            tree.blockSignals(True)
            try:
                for item, parent, index in sorted(positions, key=lambda p: p[2]):
                    self._insert_item(item, parent, index)
                self._put_back_in_draw_order(datasets_before, removed_ids)
            finally:
                tree.blockSignals(False)

        return remove, restore, removed_datasets

    def _move_out_all_but(self, dataset_ids, folder):
        """フォルダの中の、dataset_ids に無いデータセットを、フォルダのすぐ後ろに出す。"""
        parent, index = self._position_of(folder)
        if index == -1:
            return
        later = [leaf for leaf in self.dataset_items(folder) if id(item_dataset(leaf)) not in dataset_ids]
        for offset, leaf in enumerate(later, start=1):
            self.detach_item(leaf)
            self._insert_item(leaf, parent, index + offset)

    def _put_back_in_draw_order(self, datasets_before, removed_ids):
        """消したデータセットを、それぞれ消す前に直前にあったもののすぐ後ろへ戻す。"""
        datasets = self._project.datasets
        for i, dataset in enumerate(datasets_before):
            if id(dataset) in removed_ids:
                datasets.insert(self.find_row(datasets_before[i - 1]) + 1 if i else 0, dataset)

    # --- 描画順とツリーの順 ---

    def tree_order(self):
        """ツリーの表示順(深さ優先)に並べたデータセット。"""
        return [item_dataset(item) for item in self.dataset_items()]

    def sort_tree_to_draw_order(self):
        """フォルダの中の並びを描画順に合わせる(並べ替えの Undo/Redo 用)。フォルダ自体は動かさない。"""
        tree = self.tree
        order_index = {id(ds): i for i, ds in enumerate(self._project.datasets)}
        selected_ids = {id(item_dataset(item)) for item in tree.selectedItems()}
        current_item = tree.currentItem()
        current_dataset = item_dataset(current_item) if current_item else None

        tree.blockSignals(True)

        def sort_children(parent_item):
            source = tree.invisibleRootItem() if parent_item is None else parent_item
            children = [source.child(i) for i in range(source.childCount())]

            dataset_positions = [i for i, c in enumerate(children) if item_dataset(c) is not None]
            dataset_items_sorted = sorted(
                (children[i] for i in dataset_positions),
                key=lambda it: order_index.get(id(item_dataset(it)), 0)
            )
            new_children = list(children)
            for pos, item in zip(dataset_positions, dataset_items_sorted):
                new_children[pos] = item

            for _ in range(source.childCount()):
                source.takeChild(0)
            for item in new_children:
                source.addChild(item)

            for item in new_children:
                if item_dataset(item) is None:
                    sort_children(item)

        sort_children(None)

        for item in self.dataset_items():
            ds = item_dataset(item)
            if id(ds) in selected_ids:
                item.setSelected(True)
            if ds is current_dataset:
                tree.setCurrentItem(item)
        tree.blockSignals(False)

    # --- 保存用のフォルダ構造 ---

    def group_tree(self):
        """ツリーから保存用のフォルダ構造を作る。"""
        def walk(parent_item):
            children = []
            source = self.tree.invisibleRootItem() if parent_item is None else parent_item
            for i in range(source.childCount()):
                child = source.child(i)
                dataset = item_dataset(child)
                if dataset is not None:
                    children.append({'dataset': dataset})
                else:
                    children.append({'name': child.text(0), 'children': walk(child)})
            return children
        return {'name': '', 'children': walk(None)}

    def rebuild_tree(self):
        """保存用のフォルダ構造からツリーを作り直す(読み込みのあと)。"""
        tree = self.tree
        tree.clear()

        def build(node, parent_item):
            for child_node in node.get('children', []):
                if 'dataset' in child_node:
                    self._make_dataset_item(child_node['dataset'], parent_item)
                else:
                    folder_item = self.add_folder(child_node.get('name', 'フォルダ'), parent_item)
                    build(child_node, folder_item)

        build(self._project.dataset_group_tree, None)

    # --- 検索 ---

    def filter_by_name(self, text):
        """名前に検索文字列を含むデータセットだけを出す。フォルダは中に1つでも当たりがあれば出す。"""
        query = text.strip().lower()

        def apply_filter(item):
            dataset = item_dataset(item)
            if dataset is not None:
                visible = (not query) or (query in dataset.name.lower())
                item.setHidden(not visible)
                return visible
            any_child_visible = False
            for i in range(item.childCount()):
                if apply_filter(item.child(i)):
                    any_child_visible = True
            item.setHidden(bool(query) and not any_child_visible)
            return any_child_visible or not query

        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            apply_filter(root.child(i))
