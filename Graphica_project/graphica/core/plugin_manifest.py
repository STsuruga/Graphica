"""
プラグインのマニフェスト(plugin.json)の読み込みと検証。

プラグイン API の版は "主番号.小番号"。壊す変更で主番号を、互換のある追加で小番号を上げる。
plugin.json の api_version は、主番号が本体と同じで小番号が本体以下なら読み込む
(使う機能がそろっている)。合わないプラグインは import する前に弾く。
entry_point キーは予約済みで未使用(常にパッケージの __init__.py の register(api) を呼ぶ)。
"""
import json
import os
from typing import Any

PLUGIN_API_VERSION = "2.4"
PLUGIN_MANIFEST_FILENAME = "plugin.json"

ICON_SUFFIXES = (".png", ".jpg", ".jpeg")

_REQUIRED_MANIFEST_KEYS = ("name", "version", "api_version")


class PluginManifestError(Exception):
    """plugin.json が無い・壊れている・api_version が合わない(呼び出し側はそのプラグインを飛ばす)。"""


def load_plugin_manifest(plugin_dir: str) -> dict[str, Any]:
    """plugin_dir/plugin.json を辞書で返す。不正なら PluginManifestError。"""
    manifest_path = os.path.join(plugin_dir, PLUGIN_MANIFEST_FILENAME)
    if not os.path.exists(manifest_path):
        raise PluginManifestError(
            f"{PLUGIN_MANIFEST_FILENAME} が見つかりません(プラグインディレクトリ直下に必須です)。"
        )

    try:
        with open(manifest_path, encoding='utf-8') as f:
            manifest = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        raise PluginManifestError(f"{PLUGIN_MANIFEST_FILENAME} の読み込みに失敗しました: {e}") from e

    if not isinstance(manifest, dict):
        raise PluginManifestError(f"{PLUGIN_MANIFEST_FILENAME} はJSONオブジェクトである必要があります。")

    missing_keys = [k for k in _REQUIRED_MANIFEST_KEYS if k not in manifest]
    if missing_keys:
        raise PluginManifestError(
            f"{PLUGIN_MANIFEST_FILENAME} に必須キーがありません: {', '.join(missing_keys)}"
        )

    if not is_compatible_api_version(manifest["api_version"]):
        raise PluginManifestError(
            f"api_version '{manifest['api_version']}' はサポート対象外です"
            f"(このGraphicaのプラグインAPIは '{PLUGIN_API_VERSION}'。主番号が同じで、"
            f"小番号がこれ以下のプラグインを読み込めます)。"
        )

    return manifest


def read_manifest_loosely(plugin_dir: str) -> dict[str, Any] | None:
    """検証せずに読む(使えないプラグインの名前や版を見せるため)。辞書として読めなければ None。"""
    try:
        with open(os.path.join(plugin_dir, PLUGIN_MANIFEST_FILENAME), encoding='utf-8') as f:
            manifest = json.load(f)
    except (OSError, ValueError, RecursionError):
        return None
    return manifest if isinstance(manifest, dict) else None


def manifest_mtime(plugin_dir: str) -> int | None:
    """plugin.json の更新時刻。入れ直すと変わる。無ければ None。"""
    try:
        return os.stat(os.path.join(plugin_dir, PLUGIN_MANIFEST_FILENAME)).st_mtime_ns
    except OSError:
        return None


def manifest_icon_path(plugin_dir: str, manifest: dict[str, Any] | None) -> str | None:
    """plugin.json の icon が指す画像の絶対パス。無い・使えないときは None。

    プラグインのフォルダの中の PNG / JPEG だけ。SVG は別のファイルを参照できるので受け付けない。文字列だけで
    分かる外への指定(絶対パス、ドライブ、\\\\server\\share、..)は、ファイルに触る前に断る。
    """
    value = (manifest or {}).get("icon")
    if not isinstance(value, str) or not value.strip():
        return None
    parts = value.strip().replace("\\", "/").split("/")
    if ":" in value or "\0" in value or any(part in ("", ".", "..") for part in parts):
        return None
    if not parts[-1].lower().endswith(ICON_SUFFIXES):
        return None
    root = os.path.realpath(plugin_dir)
    path = os.path.realpath(os.path.join(root, *parts))  # リンクで外へ出ていないかは、たどった先で確かめる
    try:
        inside = os.path.commonpath([root, path]) == root
    except ValueError:
        return None
    return path if inside and os.path.isfile(path) else None


def parse_api_version(text: object) -> tuple[int, int] | None:
    """ "2.1" -> (2, 1)。形が違えば None。"""
    parts = str(text).split(".")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None
    return int(parts[0]), int(parts[1])


def is_compatible_api_version(plugin_api_version: object, app_api_version: str = PLUGIN_API_VERSION) -> bool:
    plugin = parse_api_version(plugin_api_version)
    app = parse_api_version(app_api_version)
    return plugin is not None and app is not None and plugin[0] == app[0] and plugin[1] <= app[1]
