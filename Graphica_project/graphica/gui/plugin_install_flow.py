"""プラグインの zip を選んで入れる操作(環境設定の「プラグイン」タブと、左の「プラグイン」のページの両方から呼ぶ)。"""
from graphica.core.i18n import tr
from graphica.gui import dialog_dirs, notify


def choose_and_install_zip(parent):
    """入れたプラグインのフォルダ名を返す。やめた・失敗したときは None(失敗はその場で知らせる)。"""
    zip_path, _ = dialog_dirs.get_open_file_name(
        parent, dialog_dirs.OTHER, tr("プラグインをインストール"), tr("Zip files (*.zip)")
    )
    if not zip_path:
        return None

    from graphica.core.plugin_install import PluginInstallError, install_plugin_zip
    try:
        installed_name = install_plugin_zip(zip_path)
    except (PluginInstallError, OSError) as e:
        notify.critical(parent, tr("インストール失敗"), str(e))
        return None

    notify.information(
        parent, tr("インストール完了"),
        tr("プラグイン '{name}' をインストールしました。次回起動時に有効になります。").format(
            name=installed_name
        ),
    )
    return installed_name
