# テストカバレッジ

計測日: 2026-12-27  
対象: `graphica`(設定は `pyproject.toml` の `[tool.coverage.*]`)

このファイルは `bash scripts/run_coverage.sh` が自動生成する。手で編集しても次回の実行で上書きされる。

**最新のレポート(ソースの行ごとの色付き表示): https://stsuruga.github.io/Graphica/coverage/**  
CI が master への push ごとに更新する。このファイルの数字はリリース前に手元で計測してコミットしたもの。

## 全体

| 指標 | 値 |
|---|---|
| 行カバレッジ | **95.2%** (31,918 / 33,057 行) |
| 分岐カバレッジ | 90.0% (7,674 / 8,526) |
| 対象ファイル数 | 251 |

## パッケージ別

| パッケージ | ファイル | 行カバレッジ |
|---|---:|---:|
| `graphica` | 2 | 31.2% |
| `graphica/ai` | 7 | 91.5% |
| `graphica/assets` | 1 | 0.0% |
| `graphica/assets/icons` | 1 | 0.0% |
| `graphica/core` | 60 | 97.8% |
| `graphica/gui` | 62 | 95.7% |
| `graphica/gui/ai_link` | 5 | 93.8% |
| `graphica/gui/builders` | 9 | 98.7% |
| `graphica/gui/datasets` | 13 | 97.7% |
| `graphica/gui/datasets/operations` | 8 | 97.3% |
| `graphica/gui/dialogs` | 7 | 97.8% |
| `graphica/gui/mixins` | 6 | 95.2% |
| `graphica/gui/panels` | 3 | 95.5% |
| `graphica/gui/rendering` | 10 | 97.6% |
| `graphica/gui/shell` | 22 | 97.4% |
| `graphica/gui/tools` | 11 | 93.0% |
| `graphica/gui/widgets` | 17 | 97.7% |
| `graphica/models` | 2 | 99.4% |
| `graphica/plugin` | 3 | 97.8% |
| `graphica/plugins/example_plugin` | 1 | 66.7% |
| `graphica/sample_data` | 1 | 0.0% |

## カバーが薄いモジュール(行カバレッジ 60% 未満、20行以上のもの)

| モジュール | 行カバレッジ | 行数 |
|---|---:|---:|
| `graphica\__main__.py` | 26.4% | 77 |
| `graphica\gui\render_worker.py` | 51.5% | 114 |
| `graphica\ai\bridge.py` | 51.8% | 63 |

## 数字の読み方

- **GUIのコードは行カバレッジが低く出やすい**。ダイアログのボタンハンドラのように「実際に押さないと通らない」経路が多く、ここを100%に近づけること自体は目的ではない。
- `tests/test_export_preview_panel.py` は全件パスした後の終了処理でセグフォルトする既知の問題があり、そのチャンクの計測結果は書き出されない。関係するモジュールは**実際より低く出る**。
- モジュールごとの数字と**通っていない行番号**は [`COVERAGE_DETAILS.md`](COVERAGE_DETAILS.md)。ソースと並べて色付きで見たい場合は https://stsuruga.github.io/Graphica/coverage/ (手元なら `htmlcov/index.html`)。
- **公開レポートは macOS の CI で計測している**。Windows でしか通らない分岐は未到達になるため、手元(Windows)で計測したこのファイルの数字とはわずかにずれることがある。
