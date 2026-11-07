# Peripheral Battery Bar

Windows 11 のタスクバーに、ワイヤレスマウスのバッテリー残量を常に表示する常駐アプリです。
メーカー純正ソフトを開かなくても、タスクバーを見るだけで残量がわかります。

## 対応デバイス

| デバイス | 接続 |
| --- | --- |
| Razer Basilisk V3 Pro | 有線 / 2.4GHz ワイヤレス / Razer Mouse Dock Pro |
| ATTACK SHARK R6 SUPERLIGHT | 有線 / 2.4GHz ワイヤレス |

## 主な機能

- タスクバーの通知領域の左側に残量(%)と充電状態を表示
- クリックで詳細パネル、右クリックでメニュー(更新間隔、自動起動など)
- 全画面の動画・ゲーム中は自動で非表示
- マウスがスリープ中で応答しないときは、最後に取得した値を灰色で表示
- タスクバーに表示できない環境では、通知領域アイコンでの表示に切り替え可能
- Windows ログイン時の自動起動

## 動作環境

- Windows 11
- 起動に Python 3.11〜3.14 が必要です(見つからない場合は、初回実行時に 3.13 のインストールを試みます)。

## 使い方

すべてのファイルは [`PeripheralBatteryBar_v0.17`](PeripheralBatteryBar_v0.17) フォルダにあります。

### 1. ダウンロード

```bash
git clone https://github.com/A-ryo725/mouse_battery_checker.git
```

または GitHub の **Code → Download ZIP** でダウンロードして展開してください。

### 2. exe を作って起動する(おすすめ)

1. `PeripheralBatteryBar_v0.17\build_exe.bat` をダブルクリックします。初回は必要なパッケージのインストールに数分かかります。
2. 完成した `PeripheralBatteryBar_v0.17\dist\PeripheralBatteryBar\PeripheralBatteryBar.exe` をダブルクリックすると起動します。

一度 exe を作れば、それ以降は exe を起動するだけで使えます。

### Python で直接起動する

exe を作らずに `PeripheralBatteryBar_v0.17\run.bat` をダブルクリックしても起動できます。

## ドキュメント

- [README_JA.md](PeripheralBatteryBar_v0.17/README_JA.md): 詳しい使い方・設定・トラブル対応
- [CHANGELOG_JA.md](PeripheralBatteryBar_v0.17/CHANGELOG_JA.md): 変更履歴

## フォルダ構成

```
PeripheralBatteryBar_v0.17/
├── app.py                 # エントリポイント
├── peripheral_battery/    # アプリ本体
│   ├── providers/         # デバイスごとの残量取得処理
│   └── ui/                # タスクバーのバー・パネル・メニュー
├── tests/                 # 単体テスト
├── build_exe.bat          # exe を作成
├── run.bat                # Python で起動
└── ...
```

## 別のマウスへの対応を追加するには

`peripheral_battery/providers/` に `BatteryProvider` を継承したクラスを作り、`peripheral_battery/providers/__init__.py` の `PROVIDER_CLASSES` に追加してください。

## ライセンス

[MIT License](PeripheralBatteryBar_v0.17/LICENSE.txt)
