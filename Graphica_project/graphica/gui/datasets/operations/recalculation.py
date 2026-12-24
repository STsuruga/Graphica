"""元のデータが変わった結果を、同じ設定で計算し直す。自動では行わず、利用者が押したときだけ動く。

名前・色・線の種類などの見た目は変えない。元の結果も古ければ、先にそちらから計算し直す。
"""
import copy

import numpy as np
from PySide6.QtWidgets import QMessageBox

from graphica.core.analysis import calculate_curve_fit, calculate_multi_peak_fit
from graphica.core.data_fingerprint import source_has_changed
from graphica.core.dataset import COLUMN_REFERENCE_FIELDS
from graphica.core.i18n import tr
from graphica.core.peak_components import component_quantities
from graphica.gui import notify
from graphica.gui.datasets.operations import fitting
from graphica.gui.datasets.operations.calculations import CALCULATIONS, derived
from graphica.gui.datasets.operations.runner import Operation
from graphica.gui.task_runner import TaskRunner

RECALCULATION_RUNNER = fitting.RECALCULATION_RUNNER
_SINGLE_FITS = ('curve_fit', 'batch_curve_fit')
_MULTI_PEAK = ('multi_peak_fit', 'multi_peak_component')
_NO_SETTINGS = "計算の設定が残っていないため、計算し直せません。"


def can_recalculate(dataset):
    operation = (getattr(dataset, 'provenance', None) or {}).get('operation')
    return operation in CALCULATIONS or operation in _SINGLE_FITS or operation in _MULTI_PEAK


def _calculated_together(dataset, datasets):
    """同じ1回の計算でできたもの(多峰フィットの合計と成分、ベースライン補正の結果とベースライン)。dataset 自身を含む。"""
    provenance = dataset.provenance
    operation, params = provenance['operation'], provenance['params']

    def same(other):
        found = other.provenance
        if not found or found['source_dataset_ids'] != provenance['source_dataset_ids']:
            return False
        if operation in _MULTI_PEAK:
            return found['operation'] in _MULTI_PEAK and found['params'].get('params') == params.get('params')
        if operation.startswith('baseline_'):
            return found['operation'] == operation and _without_output(found['params']) == _without_output(params)
        return False

    return [other for other in datasets if other is dataset or same(other)]


def _without_output(params):
    return {key: value for key, value in params.items() if key != 'output'}


def datasets_to_recalculate(dataset, datasets):
    """計算し直す順(元が先)に並べたリスト。dataset はいつも含め、元の結果は古いものだけを含める。"""
    by_id = {other.dataset_id: other for other in datasets}
    ordered, visited, outdated = [], set(), {}

    def visit(current, wanted):
        if current.dataset_id in visited:
            return outdated.get(current.dataset_id, False)
        visited.add(current.dataset_id)
        provenance = current.provenance or {}
        old = wanted
        for index, source_id in enumerate(provenance.get('source_dataset_ids') or []):
            source = by_id.get(source_id)
            if source is not None:
                old = visit(source, False) or source_has_changed(provenance, index, source) or old
        outdated[current.dataset_id] = old
        if old:
            for other in _calculated_together(current, datasets):
                visited.add(other.dataset_id)
                outdated[other.dataset_id] = True
                ordered.append(other)
        return old

    visit(dataset, True)
    return ordered


def _single_fit(dataset, source):
    result = dataset.fit_result
    if result is None:
        raise ValueError(tr(_NO_SETTINGS))
    weighted = bool(result.get('weighted'))
    fingerprints = fitting.fingerprints_of(source, weighted)
    sigma = _errors(source) if weighted else None
    settings = {key: result.get(key) or None for key in ('p0_overrides', 'fixed_params', 'bounds')}
    x_range = tuple(result['x_range']) if result.get('x_range') else None
    loss = result.get('loss', 'linear')
    fit = calculate_curve_fit(
        source.x_data, source.y_data, result['fit_type'], custom_formula=result.get('custom_formula'), sigma=sigma,
        x_range=x_range, absolute_sigma=result.get('sigma_kind') != 'relative', loss=loss,
        model_id=result.get('fit_model_id'), **settings)
    made, _text = fitting.dataset_from_fit(
        source, fit, result['fit_type'], result.get('custom_formula'), sigma, x_range, settings['p0_overrides'],
        settings['fixed_params'], settings['bounds'], dataset.fit_band_display, loss,
        dataset.provenance['operation'], fitting.count_excluded_points(source), fingerprints)
    return [_calculated_values(made)]


def _errors(source):
    if source.y_err_data is None:
        raise ValueError(tr("「{name}」に誤差の列が無いため、誤差の重みを付けたフィットをやり直せません。").format(name=source.name))
    return source.y_err_data


def _multi_peak_fit(group, source):
    """初期値には、前の答えの位置・高さ・幅を使う(置いた初期値は保存していない)。"""
    params = group[0].provenance['params']
    guesses = [{'center': found['center'][0], 'height': found['height'][0], 'width': found['fwhm'][0]}
               for found in component_quantities(params)]
    if not guesses or any(value is None for guess in guesses for value in guess.values()):
        raise ValueError(tr(_NO_SETTINGS))
    weighted = bool(params.get('weighted'))
    fingerprints = fitting.fingerprints_of(source, weighted)
    sigma = _errors(source) if weighted else None
    settings = {key: params.get(key) or None for key in ('x_range', 'p0_overrides', 'fixed_params', 'bounds')}
    fit = calculate_multi_peak_fit(
        source.x_data, source.y_data, params['component_type'], guesses, baseline_type=params['baseline_type'],
        sigma=sigma, absolute_sigma=params.get('sigma_kind') != 'relative', **settings)
    made = fitting.multi_peak_datasets(
        source, fit, dict(settings, weighted=weighted, excluded_points=fitting.count_excluded_points(source)), True, fingerprints)
    by_component = {found.provenance['params'].get('component'): found for found in made}
    return [_calculated_values(by_component[dataset.provenance['params'].get('component')]) for dataset in group]


def _calculated_values(made):
    values = {name: getattr(made, name) for name in ('df', 'x_col_name', 'y_col_name', 'provenance')}
    if made.fit_result is not None:
        values.update(fit_result=made.fit_result, fit_info=made.fit_info, fit_band_display=made.fit_band_display)
    return values


def _recalculate_group(group, sources):
    operation = group[0].provenance['operation']
    if operation in _SINGLE_FITS:
        return _single_fit(group[0], sources[0])
    if operation in _MULTI_PEAK:
        return _multi_peak_fit(group, sources[0])
    # 等間隔の格子は設定として残っていないので、今の結果の X を使う
    return [derived(operation, dataset.provenance['params'], sources, np.asarray(dataset.df.iloc[:, 0]))
            for dataset in group]


def recalculate(ordered, datasets, report_progress=None, is_cancelled=None):
    """[(dataset_id, 新しい属性)] を返す。datasets は書き換えない(裏のスレッドで動く)。

    先に計算し直した結果を、次の計算の元に使う。
    """
    current = {dataset.dataset_id: dataset for dataset in datasets}
    wanted = {dataset.dataset_id for dataset in ordered}
    results, done = [], set()
    for dataset in ordered:
        if dataset.dataset_id in done:
            continue
        if not can_recalculate(dataset):
            raise ValueError(tr("「{name}」は、計算し直せない処理で作られています。").format(name=dataset.name))
        provenance = dataset.provenance
        names = provenance.get('source_dataset_names') or []
        sources = []
        for index, source_id in enumerate(provenance['source_dataset_ids']):
            if source_id not in current:
                name = names[index] if index < len(names) else "?"
                raise ValueError(tr("元のデータ「{name}」がこのタブに無いため、計算し直せません。").format(name=name))
            sources.append(current[source_id])
        group = [other for other in _calculated_together(dataset, datasets) if other.dataset_id in wanted]
        try:
            made = _recalculate_group(group, sources)
        except KeyError:
            raise ValueError(tr(_NO_SETTINGS)) from None
        for member, values in zip(group, made):
            done.add(member.dataset_id)
            updated = copy.copy(member)
            for name, value in values.items():
                setattr(updated, name, value)
            current[member.dataset_id] = updated
            results.append((member.dataset_id, values))
    return results


def changes_to_apply(results, datasets):
    """([(データセット, 新しい属性)], 除外した点を引き継げなかったデータセットの名前)。

    描く列の選び方と、除外した点は残す。計算し直して点の並びが変わったら、除外は引き継げない。
    """
    by_id = {dataset.dataset_id: dataset for dataset in datasets}
    changes, dropped = [], []
    for dataset_id, found in results:
        dataset, values = by_id[dataset_id], dict(found)
        old_df, new_df = dataset.df, values['df']
        for field in COLUMN_REFERENCE_FIELDS:
            chosen = getattr(dataset, field)
            if chosen is None or chosen in new_df.columns:
                values[field] = chosen
            else:
                values.setdefault(field, None)
        if 'masked_row_indices' not in values:
            same_points = len(old_df) == len(new_df) and np.array_equal(old_df.iloc[:, 0], new_df.iloc[:, 0])
            values['masked_row_indices'] = list(dataset.masked_row_indices) if same_points else []
        if set(dataset.masked_row_indices) - set(values['masked_row_indices']):
            dropped.append(dataset.name)
        changes.append((dataset, values))
    return changes, dropped


# --- 画面からの入口 ---

def recalculate_dataset(op, dataset):
    """計算は裏で行い、終わったら Undo 1回分でまとめて置き換える。"""
    if not can_recalculate(dataset):
        op.stop_with_information(tr("「{name}」は、計算し直せない処理で作られています。").format(name=dataset.name))
    fitting.ensure_idle(op, RECALCULATION_RUNNER, tr("計算し直しています。終わるまでお待ちください。"))
    # 計算の間に編集されても、計算に使った値と指紋が食い違わないよう、控えで計算する
    datasets = [_frozen_copy(other) for other in _needed(dataset, op.host.datasets())]
    copied = next(other for other in datasets if other.dataset_id == dataset.dataset_id)
    runner = TaskRunner(recalculate, datasets_to_recalculate(copied, datasets), datasets)
    runner.succeeded.connect(lambda results: _on_recalculated(op, dataset, results))
    runner.failed.connect(lambda message: _on_failed(op, message))
    op.state.runners[RECALCULATION_RUNNER] = runner
    op.host.set_recalculate_button_enabled(False)
    runner.start()


def _needed(dataset, datasets):
    """計算し直すものと、その元のデータ。"""
    needed = {dataset.dataset_id}
    for target in datasets_to_recalculate(dataset, datasets):
        needed.update([target.dataset_id, *target.provenance['source_dataset_ids']])
    return [other for other in datasets if other.dataset_id in needed]


def _frozen_copy(dataset):
    copied = copy.copy(dataset)
    copied.df = dataset.df.copy()
    return copied


def _finish(op):
    fitting.finish_runner(op, RECALCULATION_RUNNER)
    op.host.set_recalculate_button_enabled(True)


def _on_failed(op, message):
    _finish(op)
    notify.warning(op.parent, op.title, tr("計算し直せませんでした:") + f"\n{message}")


def _on_recalculated(op, dataset, results):
    _finish(op)
    datasets = op.host.datasets()
    if not {dataset_id for dataset_id, _values in results} <= {other.dataset_id for other in datasets}:
        op.host.show_status(tr("計算の間にデータが削除されたため、計算し直しをやめました。"), 6000)
        return
    changes, dropped = changes_to_apply(results, datasets)
    lost = [f"{member.name}: {', '.join(map(str, columns))}" for member, values in changes
            if (columns := [name for name in member.df.columns if name not in values['df'].columns])]
    if lost:
        answer = notify.question(
            op.parent, op.title,
            tr("計算し直すと、結果に後から足した列が消えます。続けますか?") + "\n\n" + "\n".join(lost),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
    with op.host.batched_undo_group(tr("「{name}」を計算し直す").format(name=dataset.name)):
        for member, values in changes:
            old_values = {name: getattr(member, name) for name in values}
            # DataFrame を含む辞書は == で比べられない
            op.host.push_property_change(member, old_values, values, op.title, skip_if_unchanged=False)
    text = tr("計算し直しました: {names}").format(names=", ".join(member.name for member, _values in changes))
    if dropped:
        text += " " + tr("点の並びが変わったため、除外を外しました: {names}").format(names=", ".join(dropped))
    op.host.show_status(text, 6000)


def recalculate_operation(dataset):
    return Operation(tr("同じ設定で計算し直す"), lambda op: recalculate_dataset(op, dataset))
