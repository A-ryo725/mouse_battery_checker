# Peripheral Battery Bar v0.17

Windows 11 のタスクバーに **Razer Basilisk V3 Pro** と **ATTACK SHARK R6 SUPERLIGHT** のバッテリー残量を表示する常駐アプリです。
バージョンごとの変更点は `CHANGELOG_JA.md` を参照してください。

## 起動

### exe で起動する(おすすめ)

1. `build_exe.bat` をダブルクリックします。初回は `.venv` を作成し、必要なパッケージ(PySide6 / hidapi / PyInstaller)をインストールしてから exe を作成します(数分かかります)。
2. `dist\PeripheralBatteryBar\PeripheralBatteryBar.exe` をダブルクリックすると起動します。

- 一度作れば、以降は exe を起動するだけで使えます。Python やコンソールウィンドウは不要です。
- exe は `dist\PeripheralBatteryBar\` フォルダ内の他のファイルと一緒に動きます。**exe だけを取り出さず、フォルダごと**置いておく・配布してください(フォルダ全体で約115MB)。
- 起動しやすくするには、exe をスタートやタスクバーにピン留めするか、デスクトップにショートカットを作ってください。
- 自動起動がオンの場合、exe を起動すると自動起動の登録先が exe に切り替わります。フォルダを移動したときは、移動先の exe を一度起動すれば登録も更新されます。
- コードを変更したときは、`build_exe.bat` をもう一度実行すると exe も更新されます。アプリ(exe・Python 版とも)を起動したままでもビルドできます。
- `dist\` と `build\` は `.gitignore` 済みなので、GitHub には含まれません。

### Python で起動する

`run.bat` を実行してください。初回は `.venv` を作成して必要なパッケージ(PySide6 / hidapi)をインストールします。

| ファイル | 用途 |
| --- | --- |
| `run.bat` | 通常起動(コンソールなし) |
| `run_console.bat` | コンソール付きで起動(エラー確認用) |
| `run_demo.bat` | HID にアクセスせずサンプル値で表示 |
| `run_tests.bat` | 単体テストを実行 |
| `collect_diagnostics.bat` | 不具合報告用の診断ファイルを作成 |
| `build_exe.bat` | PyInstaller で `dist\PeripheralBatteryBar\` に exe を作成(フォルダごと配布) |

同時に起動できるのは1つだけです(exe 版と Python 版も同時には起動できません)。以前のバージョンが動いている場合は、右クリック →「終了」で先に終了してください。

## 使い方

- **左クリック**: 詳細パネルを開く/閉じる(パネル外をクリックしても閉じます)
- **右クリック**: メニュー
  - 今すぐ更新 / 更新間隔(1・2・5・10分、既定2分)
  - Windows起動時に自動起動(初回起動時に確認ダイアログが出ます)
  - 通知領域アイコンで表示(タスクバーに表示できない環境向け)
  - 未接続のデバイスも表示
  - 診断ログを記録(既定オフ)/ 診断ログを開く

### 表示の挙動

- クイック設定・通知センター・通常の最大化ではバーを表示したまま、F11 / 全画面動画 / 全画面ゲームでは非表示になります。
- バーは Explorer のタスクバー(`Shell_TrayWnd`)の子ウィンドウとして表示されます。Explorer が再起動しても約2秒以内に再接続します。接続に失敗し続けた場合は通知領域アイコンへ自動で切り替わります。
- マウスがスリープ中などで応答しない場合は、最後に取得した値を灰色で最大30分表示します。
- 副モニターのタスクバーには表示されません。

## 設定とログ

`%LOCALAPPDATA%\PeripheralBatteryBar\` に保存されます。

- `settings.json`: 設定。メニューにない項目として `always_mouse_hook`(`true` で v0.16 の常駐マウスフック動作)があります。
- `diagnostic.log`: 「診断ログを記録」がオンのときのみ作成(512KB × 最大4ファイルでローテーション)。
- `device_report.txt`: `collect_diagnostics.bat` で作成。
