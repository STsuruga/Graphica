"""曲線フィット(単発・一括・多峰分離)と、フィット結果の再表示・注釈への焼き込みの本体。"""
import numpy as np
import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QProgressDialog

from graphica.gui import notify
from graphica.core.analysis import (calculate_confidence_band, calculate_curve_fit, fit_curve_task,
                                    get_fit_model_id, multi_peak_fit_task)
from graphica.core.data_fingerprint import changed_source_text, changed_sources, source_fingerprint
from graphica.core.dataset import Dataset
from graphica.core.fit_models import fit_type_label
from graphica.core.fit_quality import fit_problems, reduced_chi_squared
from graphica.core.fit_report import CSV_COLUMNS, fit_csv_rows, without_bulky_parts
from graphica.core.peak_components import component_curves, component_quantities
from graphica.core.i18n import tr
from graphica.core.provenance import build_provenance
from graphica.gui.datasets.operations.runner import Operation
from graphica.gui.dialogs import FitDialog, MultiPeakFitDialog, ResultDialog
from graphica.gui.task_runner import TaskRunner


_WEIGHTING_KEYS = ('sigma_kind', 'chi_squared', 'degrees_of_freedom')


def _conditions(weighted, x_range, p0_overrides, fixed_params, bounds):
    return {
        'weighted': bool(weighted),
        'x_range': [float(x_range[0]), float(x_range[1])] if x_range is not None else None,
        'p0_overrides': dict(p0_overrides) if p0_overrides else {},
        'fixed_params': dict(fixed_params) if fixed_params else {},
        'bounds': {k: [float(v[0]), float(v[1])] for k, v in bounds.items()} if bounds else {},
    }


def build_fit_result_dict(fit_type, custom_formula, fit, weighted, x_range, source_dataset,
                          p0_overrides=None, fixed_params=None, bounds=None, loss='linear', excluded_points=0):
    """Dataset.fit_result に保存する形。pickle と JSON の両方で往復できるよう素の Python 型にする。"""
    popt, pcov, perr = fit['popt'], fit['pcov'], fit['perr']
    conditions = _conditions(weighted, x_range, p0_overrides, fixed_params, bounds)
    return {
        'fit_type': fit_type,
        'fit_model_id': get_fit_model_id(fit_type),
        'custom_formula': custom_formula,
        'param_names': list(fit['param_names']),
        'params': [float(v) for v in popt],
        'param_errors': [float(v) for v in perr],
        'covariance': [[float(v) for v in row] for row in pcov],
        'r_squared': float(fit['r_squared']),
        'residuals': [float(v) for v in fit['residuals']],
        'residual_x': [float(v) for v in fit['x_data_used']],
        'weighted': bool(weighted),
        'x_range': conditions['x_range'],
        'source_dataset_id': source_dataset.dataset_id,
        'source_dataset_name': source_dataset.name,
        'p0_overrides': conditions['p0_overrides'],
        'fixed_params': conditions['fixed_params'],
        'bounds': conditions['bounds'],
        'loss': loss,
        **{key: fit[key] for key in (*_WEIGHTING_KEYS, 'outlier_cutoff') if key in fit},
        **_problems_entry(fit, excluded_points),
    }


def _problems_entry(fit, excluded_points):
    """問題や除外した点が無ければキーごと入れない(今までのファイルと同じ中身のままにする)。"""
    return {**({'problems': list(fit['problems'])} if fit.get('problems') else {}),
            **({'excluded_points': int(excluded_points)} if excluded_points else {})}


def fingerprints_of(source, weighted):
    """計算に使うデータの指紋。フィットを始めるときに取る(計算の間に変わることがある)。"""
    return [source_fingerprint(source, ('x', 'y', 'y_err') if weighted else ('x', 'y'))]


def count_excluded_points(dataset):
    """除外してある行の数。フィットを始めるときに数える(計算の間に変わることがある)。"""
    return len(dataset.df) - len(dataset.visible_df)


def build_multi_peak_fit_result_dict(fit, source_dataset, weighted=False, x_range=None, p0_overrides=None,
                                     fixed_params=None, bounds=None, excluded_points=0):
    """多峰分離版。component_type / n_components は core/methods_text.py が参照するので名前を変えない。"""
    popt, pcov, perr = fit['popt'], fit['pcov'], fit['perr']
    return {
        'fit_type': 'multi_peak',
        'component_type': fit['component_type'],
        'n_components': fit['n_components'],
        'baseline_type': fit['baseline_type'],
        'components': fit['components'],
        'param_names': list(fit['param_names']),
        'params': [float(v) for v in popt],
        'param_errors': [float(v) for v in perr],
        'covariance': [[float(v) for v in row] for row in pcov],
        'r_squared': float(fit['r_squared']),
        'residuals': [float(v) for v in fit['residuals']],
        'residual_x': [float(v) for v in fit['x_data_used']],
        'source_dataset_id': source_dataset.dataset_id,
        'source_dataset_name': source_dataset.name,
        **_conditions(weighted, x_range, p0_overrides, fixed_params, bounds),
        **{key: fit[key] for key in _WEIGHTING_KEYS if key in fit},
        **_problems_entry(fit, excluded_points),
    }


def add_band_columns_to_fit_df(fit_df, fit, band_type):
    """
    信頼帯・予測帯の y_lower / y_upper 列を足し、足せた band_type を返す(Dataset.fit_band_display 用)。
    自由度不足などで計算できなければ列を足さず None。フィット自体は成功なので失敗にしない。
    """
    if band_type is None:
        return None
    try:
        band = calculate_confidence_band(
            fit['x_fit'], fit['fit_func'], fit['popt'], fit['pcov'], fit['residuals'], band_type=band_type,
            x_data=fit['x_data_used'], sigma=fit.get('sigma_used'), absolute_sigma=fit.get('sigma_kind') != 'relative',
            outlier_cutoff=fit.get('outlier_cutoff'),
        )
    except ValueError:
        return None
    fit_df['y_lower'] = band['y_lower']
    fit_df['y_upper'] = band['y_upper']
    return band_type


def _param_lines(param_names, params, errors, fixed_params=None):
    """「名前 = 値 ± 標準誤差」。固定したパラメータと、誤差を持たない古い結果は値だけ。"""
    fixed = fixed_params or {}
    if errors is None:
        errors = [None] * len(params)
    text = ""
    for name, value, err in zip(param_names, params, errors):
        if err is None or name in fixed:
            text += f"  {name} = {value: .4e}\n"
        else:
            text += f"  {name} = {value: .4e} ± {err:.1e}\n"
    return text


def problem_text(fit_result):
    """結果の文の先頭に置く「確認してください」と理由。問題が無ければ空。"""
    problems = fit_problems(fit_result)
    if not problems:
        return ""
    return "⚠ " + tr("結果を確認してください。") + "\n" + "".join(f"  ・{problem}\n" for problem in problems) + "\n"


def _finished_title(fit_result, title):
    return tr("フィット結果の確認が必要です") if fit_problems(fit_result) else title


def _weighting_lines(fit_result):
    if not fit_result.get('weighted'):
        return ""
    kind = fit_result.get('sigma_kind')
    if kind is None:
        return "  (Y誤差列を重みとして使用)\n"
    text = "  (" + (tr("Y誤差列を重みとして使用: 誤差の大きさをそのまま使う") if kind == 'absolute'
                    else tr("Y誤差列を重みとして使用: 点どうしの比だけを使い、係数の誤差は残差から決める")) + ")\n"
    chi_squared, freedom = fit_result['chi_squared'], fit_result['degrees_of_freedom']
    reduced = reduced_chi_squared(fit_result)
    text += "  " + tr("χ² = {chi_squared}(自由度 {freedom})").format(chi_squared=f"{chi_squared:.4g}", freedom=freedom)
    return text + (f", χ²/{tr('自由度')} = {reduced:.3g}\n" if reduced is not None else "\n")


def _fit_summary_text(fit_result, fit_label):
    if fit_result.get('custom_formula') is not None:
        fit_label = f"{fit_label} {fit_result['custom_formula']}"
    return _result_body(fit_result, fit_label)


def _result_body(fit_result, fit_label):
    fixed_params, bounds = fit_result.get('fixed_params'), fit_result.get('bounds')
    x_range, loss = fit_result.get('x_range'), fit_result.get('loss', 'linear')
    text = f"[{fit_label}] のフィッティング結果:\n"
    text += _param_lines(fit_result.get('param_names', []), fit_result.get('params', []),
                         fit_result.get('param_errors'), fixed_params)
    text += f"  R^2 = {fit_result.get('r_squared', float('nan')): .5f}\n"
    text += _weighting_lines(fit_result)
    if fit_result.get('excluded_points'):
        text += "  (" + tr("除外した点の数") + f": {fit_result['excluded_points']})\n"
    if x_range is not None:
        text += f"  (フィット範囲: {x_range[0]: .4g} 〜 {x_range[1]: .4g})\n"
    if fixed_params:
        text += f"  (固定: {fixed_params})\n"
    if bounds:
        text += f"  (範囲拘束: {bounds})\n"
    if loss != 'linear':
        cutoff = fit_result.get('outlier_cutoff')
        text += f"  (ロバストフィット: {loss}"
        if cutoff is not None:
            text += ", " + (tr("残差が Y誤差の {cutoff} 倍を超える点の影響を抑える") if fit_result.get('weighted')
                            else tr("残差が {cutoff} を超える点の影響を抑える")).format(cutoff=f"{cutoff:.3g}")
        text += ")\n"
    return text


def _with_error(quantity, unit=""):
    value, error = quantity
    if value is None:
        return "—"
    return f"{value:.4g}" + (f" ± {error:.1g}" if error else "") + unit


def component_lines(fit_result):
    """成分ごとの中心・高さ・半値全幅・面積・面積比。"""
    text = ""
    for i, component in enumerate(component_quantities(fit_result), start=1):
        text += "  " + tr("ピーク {n}: 中心 {center}, 高さ {height}, 半値全幅 {fwhm}, 面積 {area}, 面積比 {percent}").format(
            n=i, center=_with_error(component['center']), height=_with_error(component['height']),
            fwhm=_with_error(component['fwhm']), area=_with_error(component['area']),
            percent=_with_error(component['area_percent'], " %")) + "\n"
    return text


def multi_peak_summary_text(fit_result):
    kind = fit_result.get('component_type')
    label = dict(MultiPeakFitDialog.COMPONENT_TYPES).get(kind, kind)
    text = _result_body(fit_result, f"多峰分離({label} x{fit_result.get('n_components')})")
    return text + component_lines(fit_result)


def format_fit_result_text(fit_result):
    """保存済みの fit_result だけから、フィット直後と同じ体裁の結果文を作る(再フィットしない)。"""
    if fit_result.get('fit_type') == 'multi_peak':
        return problem_text(fit_result) + multi_peak_summary_text(fit_result)
    return problem_text(fit_result) + _fit_summary_text(fit_result, fit_type_label(fit_result))


def dataset_from_fit(source, fit, fit_type, custom_formula, sigma, x_range,
                 p0_overrides, fixed_params, bounds, band_type, loss, operation, excluded_points=0, fingerprints=None):
    """フィット結果から「Fit (元の名前)」のデータセットを作る。GUI に触れないのでワーカーからも呼べる。"""
    fit_result = build_fit_result_dict(
        fit_type=fit_type, custom_formula=custom_formula, fit=fit,
        weighted=sigma is not None, x_range=x_range, source_dataset=source,
        p0_overrides=p0_overrides, fixed_params=fixed_params, bounds=bounds, loss=loss,
        excluded_points=excluded_points,
    )
    text = problem_text(fit_result) + _fit_summary_text(fit_result, fit_type)
    fit_df = pd.DataFrame({'x_fit': fit['x_fit'], 'y_fit': fit['y_fit']})
    applied_band_type = add_band_columns_to_fit_df(fit_df, fit, band_type)
    dataset = Dataset(
        name=f"Fit ({source.name})", df=fit_df, x_col_name='x_fit', y_col_name='y_fit',
        color=source.color, linestyle='--', marker='None', linewidth=source.linewidth,
        use_secondary_y=source.use_secondary_y, subplot_target=source.subplot_target,
        fit_info=text, fit_result=fit_result, fit_band_display=applied_band_type,
        provenance=build_provenance(operation, fit_result, [source], fingerprints=fingerprints),
    )
    return dataset, text


def batch_fit_worker(datasets, fit_type, custom_formula, weighting, x_range,
                     p0_overrides, fixed_params, bounds, band_type, loss='linear',
                     report_progress=None, is_cancelled=None):
    """
    一括フィットの計算(バックグラウンドのスレッドで動く。Qt には触れない)。
    1件のフィットは中断できないので、キャンセルは「残りを飛ばす」単位。
    """
    results = []
    total = len(datasets)
    for i, dataset in enumerate(datasets):
        if is_cancelled is not None and is_cancelled():
            break
        if report_progress is not None:
            report_progress(i, total, dataset.name)
        sigma = dataset.y_err_data if weighting else None
        excluded_points = count_excluded_points(dataset)
        try:
            fit = calculate_curve_fit(
                dataset.x_data, dataset.y_data, fit_type, custom_formula=custom_formula,
                sigma=sigma, x_range=x_range, absolute_sigma=weighting != 'relative',
                p0_overrides=p0_overrides, fixed_params=fixed_params, bounds=bounds, loss=loss,
            )
        except Exception as e:
            results.append({'source_name': dataset.name, 'fit_dataset': None, 'error': str(e)})
            continue
        fit_dataset, _ = dataset_from_fit(dataset, fit, fit_type, custom_formula, sigma, x_range,
                                      p0_overrides, fixed_params, bounds, band_type, loss, 'batch_curve_fit', excluded_points,
                                      fingerprints_of(dataset, sigma is not None))
        results.append({'source_name': dataset.name, 'fit_dataset': fit_dataset, 'error': None})
    return results


def stop_runner(runner):
    """実行中の QThread を破棄すると Qt がプロセスを落とすので、切断してから終わるまで待つ。"""
    try:
        runner.succeeded.disconnect()
        runner.failed.disconnect()
    except (RuntimeError, TypeError):
        pass
    runner.requestInterruption()
    runner.wait()
    runner.deleteLater()


FIT_RESULT_WINDOW = "fit"
FIT_RUNNER = "fit_runner"
BATCH_FIT_RUNNER = "batch_fit_runner"
MULTI_PEAK_FIT_RUNNER = "multi_peak_fit_runner"
RECALCULATION_RUNNER = "recalculation_runner"  # operations/recalculation.py
RUNNER_NAMES = (FIT_RUNNER, BATCH_FIT_RUNNER, MULTI_PEAK_FIT_RUNNER, RECALCULATION_RUNNER)

_BUSY_TITLE = "実行中"
_FIT_BUSY_TEXT = "別のフィット処理が実行中です。完了までお待ちください。"
_EXPORT_TITLE = "フィット結果のエクスポート"

# 計算の終わりを受ける関数は run_operation の外(Qt のシグナル)で呼ばれるので、流れを止める例外は投げない。


def _csv_table(fit_result):
    return pd.DataFrame(fit_csv_rows(fit_result), columns=list(CSV_COLUMNS), dtype=object)


def _show_result(op, title, text, csv_data, residual_x, residual_y):
    op.show_result_window(FIT_RESULT_WINDOW, lambda: ResultDialog(
        title, text, op.parent, csv_data=csv_data, residual_x=residual_x, residual_y=residual_y))


def ensure_idle(op, runner_name, text):
    if op.state.runners.get(runner_name) is not None:
        op.stop_with_information(text, title=_BUSY_TITLE)


def finish_runner(op, runner_name):
    runner = op.state.runners.get(runner_name)
    if runner is not None:
        runner.wait()
        runner.deleteLater()
        op.state.runners[runner_name] = None


# --- 単発フィット ---

def fit_current_dataset(op):
    """設定はダイアログで集め、計算はバックグラウンドで行う。"""
    source = op.current_dataset()
    ensure_idle(op, FIT_RUNNER, _FIT_BUSY_TEXT)
    x_data, y_data = source.x_data, source.y_data
    numeric_x = op.as_numbers(source, "x")
    x_min = float(np.min(numeric_x)) if len(numeric_x) else None
    x_max = float(np.max(numeric_x)) if len(numeric_x) else None
    (fit_type, custom_formula, weighting, x_range,
     p0_overrides, fixed_params, bounds, band_type, loss) = FitDialog.get_fit_type(op.parent, x_min=x_min, x_max=x_max)
    if fit_type is None:
        op.stop()
    sigma = source.y_err_data if weighting else None
    excluded_points = count_excluded_points(source)
    fingerprints = fingerprints_of(source, sigma is not None)

    runner = TaskRunner(
        fit_curve_task, x_data, y_data, fit_type, custom_formula=custom_formula,
        sigma=sigma, x_range=x_range, absolute_sigma=weighting != 'relative',
        p0_overrides=p0_overrides, fixed_params=fixed_params, bounds=bounds, loss=loss,
    )
    runner.succeeded.connect(lambda fit: _on_fit_succeeded(
        op, source, fit_type, custom_formula, sigma, x_range, p0_overrides, fixed_params, bounds, band_type, loss, fit,
        excluded_points, fingerprints,
    ))
    runner.failed.connect(lambda error_message: _on_fit_failed(op, error_message))
    op.state.runners[FIT_RUNNER] = runner
    op.host.set_fit_button_enabled(False)
    runner.start()


def _finish_fit_runner(op):
    finish_runner(op, FIT_RUNNER)
    op.host.set_fit_button_enabled(True)


def _on_fit_failed(op, error_message):
    _finish_fit_runner(op)
    notify.warning(op.parent, "フィットエラー", f"フィッティングに失敗しました:\n{error_message}")


def _on_fit_succeeded(op, source, fit_type, custom_formula, sigma, x_range,
                      p0_overrides, fixed_params, bounds, band_type, loss, fit, excluded_points=0, fingerprints=None):
    _finish_fit_runner(op)
    dataset, text = dataset_from_fit(source, fit, fit_type, custom_formula, sigma, x_range,
                                 p0_overrides, fixed_params, bounds, band_type, loss, 'curve_fit', excluded_points,
                                 fingerprints)
    op.host.add_derived_dataset(dataset, source, op.title)
    # 残差は NaN の除外とフィット範囲の適用後の点なので、x もそれに合わせる
    _show_result(op, _finished_title(dataset.fit_result, "フィッティング完了"), text,
                 _csv_table(dataset.fit_result), fit['x_data_used'], fit['residuals'])


# --- 一括フィット ---

def batch_fit_selected(op):
    """選択中の各データセットに同じ設定でフィットする。結果はまとめて足し、描き直しは1回だけ。"""
    parent = op.parent
    selected = op.selected_datasets(at_least=2, message="2つ以上のデータセットを選択してください。")
    ensure_idle(op, BATCH_FIT_RUNNER, "別のバッチフィット処理が実行中です。完了までお待ちください。")
    (fit_type, custom_formula, weighting, x_range,
     p0_overrides, fixed_params, bounds, band_type, loss) = FitDialog.get_fit_type(parent)
    if fit_type is None:
        op.stop()
    target_folder = op.host.target_folder_for_new_dataset()

    progress = QProgressDialog("バッチカーブフィットを実行中...", "キャンセル", 0, len(selected), parent)
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    progress.setMinimumDuration(0)
    progress.setValue(0)

    runner = TaskRunner(
        batch_fit_worker, selected, fit_type, custom_formula, weighting, x_range,
        p0_overrides, fixed_params, bounds, band_type, loss,
    )
    runner.progress.connect(lambda done, total, message: progress.setValue(done))
    progress.canceled.connect(runner.requestInterruption)
    runner.succeeded.connect(lambda results: _on_batch_succeeded(op, results, target_folder, progress))
    runner.failed.connect(lambda msg: _on_batch_failed(op, msg, progress))
    op.state.runners[BATCH_FIT_RUNNER] = runner
    runner.start()


def _finish_batch_runner(op, progress):
    finish_runner(op, BATCH_FIT_RUNNER)
    progress.close()


def _on_batch_failed(op, error_message, progress):
    _finish_batch_runner(op, progress)
    notify.warning(op.parent, op.title, f"バッチフィット処理に失敗しました:\n{error_message}")


def _on_batch_succeeded(op, results, target_folder, progress):
    """キャンセルされたときは、終わった分だけが results に入っている。"""
    _finish_batch_runner(op, progress)
    added = [r['fit_dataset'] for r in results if r['fit_dataset'] is not None]
    doubtful = [f"{r['source_name']}: {' '.join(fit_problems(r['fit_dataset'].fit_result))}" for r in results
                if r['fit_dataset'] is not None and fit_problems(r['fit_dataset'].fit_result)]
    succeeded = [r['source_name'] for r in results if r['fit_dataset'] is not None]
    failed = [f"{r['source_name']}: {r['error']}" for r in results
              if r['fit_dataset'] is None and r['error'] is not None]
    if added:
        op.host.add_datasets_to_folder(added, target_folder, op.title)
    if not succeeded and not failed:
        return
    message = f"{len(succeeded) - len(doubtful)}件のフィットに成功しました。"
    if doubtful:
        message += "\n\n" + tr("結果の確認が必要:") + "\n" + "\n".join(doubtful)
    if failed:
        message += "\n\n失敗:\n" + "\n".join(failed)
    notify.information(op.parent, op.title, message)


# --- 多峰分離フィット ---

def multi_peak_fit_current_dataset(op):
    """
    グラフ上のクリックで置いたピークの初期値をダイアログに引き継ぐ。ダイアログを閉じたら
    (OK でもキャンセルでも)置いた初期値は消し、配置モードも抜ける。
    """
    source = op.current_dataset()
    ensure_idle(op, MULTI_PEAK_FIT_RUNNER, _FIT_BUSY_TEXT)
    x_data, y_data = source.x_data, source.y_data
    component_type, baseline_type, initial_guesses, options = MultiPeakFitDialog.get_multi_peak_fit_settings(
        op.parent, x_data=x_data, y_data=y_data, initial_guesses=op.host.pending_peak_guesses(),
    )
    op.host.finish_peak_placement()
    if component_type is None:
        op.stop()

    weighting = options.get('weighting', False)
    sigma = source.y_err_data if weighting else None
    settings = {key: options.get(key) for key in ('x_range', 'p0_overrides', 'fixed_params', 'bounds')}
    conditions = dict(settings, weighted=sigma is not None, excluded_points=count_excluded_points(source))
    fingerprints = fingerprints_of(source, sigma is not None)

    runner = TaskRunner(multi_peak_fit_task, x_data, y_data, component_type, initial_guesses,
                        baseline_type=baseline_type, sigma=sigma, absolute_sigma=weighting != 'relative', **settings)
    runner.succeeded.connect(lambda fit: _on_multi_peak_fit_succeeded(
        op, source, fit, conditions, options.get('add_components', False), fingerprints))
    runner.failed.connect(lambda error_message: _on_multi_peak_fit_failed(op, error_message))
    op.state.runners[MULTI_PEAK_FIT_RUNNER] = runner
    op.host.set_multi_peak_fit_button_enabled(False)
    runner.start()


def _finish_multi_peak_runner(op):
    finish_runner(op, MULTI_PEAK_FIT_RUNNER)
    op.host.set_multi_peak_fit_button_enabled(True)


def _on_multi_peak_fit_failed(op, error_message):
    _finish_multi_peak_runner(op)
    notify.warning(op.parent, "多峰分離フィットエラー", f"フィッティングに失敗しました:\n{error_message}")


def _component_datasets(source, fit_result, x, fingerprints=None):
    """成分ごとの曲線(ベースラインを足したもの)と、あればベースライン。"""
    curves, baseline = component_curves(fit_result, x)
    has_baseline = fit_result['baseline_type'] != 'none'
    named = [(tr("ピーク {n}").format(n=i), curve + baseline) for i, curve in enumerate(curves, start=1)]
    if has_baseline:
        named.append((tr("ベースライン"), baseline))
    datasets = []
    for i, (name, y) in enumerate(named):
        columns = {'x_fit': x, 'y_fit': y}
        if has_baseline and i < len(curves):
            columns['y_without_baseline'] = curves[i]
        params = dict(without_bulky_parts(fit_result), component=i + 1 if i < len(curves) else 'baseline')
        datasets.append(Dataset(
            name=f"{name} ({source.name})", df=pd.DataFrame(columns), x_col_name='x_fit', y_col_name='y_fit',
            color=source.color, linestyle=':', marker='None', linewidth=source.linewidth,
            use_secondary_y=source.use_secondary_y, subplot_target=source.subplot_target,
            provenance=build_provenance('multi_peak_component', params, [source], fingerprints=fingerprints),
        ))
    return datasets


def multi_peak_datasets(source, fit, conditions, add_components, fingerprints=None):
    """合計の曲線と、add_components なら成分ごとの曲線・ベースライン。"""
    fit_result = build_multi_peak_fit_result_dict(fit, source_dataset=source, **conditions)
    datasets = [Dataset(
        name=f"MultiPeakFit ({source.name})",
        df=pd.DataFrame({'x_fit': fit['x_fit'], 'y_fit': fit['y_fit']}),
        x_col_name='x_fit', y_col_name='y_fit',
        color=source.color, linestyle='--', marker='None', linewidth=source.linewidth,
        use_secondary_y=source.use_secondary_y, subplot_target=source.subplot_target,
        fit_info=format_fit_result_text(fit_result), fit_result=fit_result,
        provenance=build_provenance('multi_peak_fit', fit_result, [source], fingerprints=fingerprints),
    )]
    if add_components:
        datasets += _component_datasets(source, fit_result, fit['x_fit'], fingerprints)
    return datasets


def _on_multi_peak_fit_succeeded(op, source, fit, conditions, add_components, fingerprints=None):
    _finish_multi_peak_runner(op)
    datasets = multi_peak_datasets(source, fit, conditions, add_components, fingerprints)
    fit_result = datasets[0].fit_result
    op.host.add_derived_datasets(datasets, source, op.title)
    _show_result(op, _finished_title(fit_result, "多峰分離フィット完了"), datasets[0].fit_info, _csv_table(fit_result),
                 fit['x_data_used'], fit['residuals'])


# --- 保存済みのフィット結果 ---

def show_fit_result(op):
    """
    現在のデータセットに保存されたフィット結果(fit_result)を、再フィットせずに表と残差で出し直す。
    続けて、要約をグラフの注釈として焼き込むかを尋ねる。
    """
    dataset = op.current_dataset()
    fit_result = dataset.fit_result
    if fit_result is None:
        # メニューは無効化しているが、別の経路から呼ばれたときのため
        op.stop_with_information(
            "このデータセットは曲線フィットの結果を持っていません。\n"
            "曲線フィットで生成されたデータセット(名前が「Fit (...)」の\n"
            "もの、またはfit_resultを保持しているもの)を選択してください。"
        )

    changed = changed_source_text(changed_sources(dataset, op.host.project.datasets))
    note = f"⚠ {changed}\n\n" if changed else ""
    _show_result(op, op.title, note + format_fit_result_text(fit_result), _csv_table(fit_result),
                 fit_result.get('residual_x'), fit_result.get('residuals'))

    reply = notify.question(
        op.parent, op.title,
        "このフィット結果の要約(パラメータ値±誤差・R^2)を、\n"
        "グラフ上のテキスト注釈として焼き込みますか?\n"
        "(焼き込み後は注釈モードで通常の注釈と同様に移動・編集・削除できます)",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No
    )
    if reply == QMessageBox.StandardButton.Yes:
        burn_fit_result_annotation(op, dataset, fit_result)


def burn_fit_result_annotation(op, dataset, fit_result):
    """
    フィット結果の要約を、手で置く注釈と同じテキスト注釈として足す(Undo でき、あとから編集できる)。
    置き場所はフィット曲線の中央の点。端やピークより、どの形の曲線でも曲線上の無難な位置になる。
    """
    axis_index = dataset.subplot_target
    if axis_index is None or axis_index >= op.host.axis_count():
        op.stop_with_warning("注釈を追加する対象のプロットが見つかりませんでした。")
    x_data, y_data = dataset.x_data, dataset.y_data
    if len(x_data) == 0:
        op.stop_with_warning("フィット曲線にデータ点が無いため、注釈を追加できませんでした。")
    mid = len(x_data) // 2
    anchor = (float(x_data[mid]), float(y_data[mid]))

    lines = [f"フィット: {fit_type_label(fit_result, '')}"]
    params = fit_result.get('params', [])
    errors = fit_result.get('param_errors', [None] * len(params))
    for name, value, err in zip(fit_result.get('param_names', []), params, errors):
        lines.append(f"{name} = {value:.4g} ± {err:.4g}" if err is not None else f"{name} = {value:.4g}")
    r_squared = fit_result.get('r_squared')
    if r_squared is not None:
        lines.append(f"R^2 = {r_squared:.5f}")

    op.host.add_annotation(axis_index, {
        'type': 'text', 'text': "\n".join(lines), 'xy': anchor, 'xytext': anchor, 'color': '#000000',
    }, description="フィット結果の注釈焼き込み")
    op.host.show_status("フィット結果を注釈として焼き込みました")


FITTING_OPERATIONS = {
    "fit_current_dataset": Operation("カーブフィット", fit_current_dataset),
    "batch_fit_selected": Operation("バッチカーブフィット", batch_fit_selected),
    "multi_peak_fit_current_dataset": Operation("多峰分離フィット", multi_peak_fit_current_dataset),
    "show_fit_result": Operation(_EXPORT_TITLE, show_fit_result),
}


def burn_operation(dataset, fit_result):
    return Operation(_EXPORT_TITLE, lambda op: burn_fit_result_annotation(op, dataset, fit_result))
