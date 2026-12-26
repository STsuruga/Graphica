"""プラグインを探すフォルダ。窓と、窓の無い描く役(render_worker.py)の両方が使う。"""
import os
import sys

from graphica.core.app_paths import get_user_plugins_dir
from graphica.gui.resources import resource_path


def is_frozen():
    return hasattr(sys, '_MEIPASS')


def plugin_search_paths():
    """プラグインの探索先(優先順)。同梱の plugins と、利用者のフォルダ(%LOCALAPPDATA%\\Graphica\\plugins)。

    同梱のフォルダはソースから動かすときだけあるので、あるときだけ加える
    (探索先は起動時に作られるので、無いものを渡すと site-packages の中に作ろうとする)。
    """
    paths = []
    bundled = resource_path("plugins")
    if not is_frozen() and os.path.isdir(bundled):
        paths.append(bundled)
    paths.append(get_user_plugins_dir())
    return paths
