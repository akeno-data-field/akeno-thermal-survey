# Akeno Thermal Survey

**MLX90640赤外線温度センサーアレイを用いた、表面温度分布の計測・記録・比較調査のためのWebベースのオープンソースソフトウェア。**

[English](README.md) · [明野データ実験フィールド](https://akeno-data-field.kenkoichiban.jp/)

## 操作画面

v0.2.0のデモモードによる日本語UIの表示例です。温度および調査内容はすべて模擬データです。画像をクリックすると拡大表示できます。

| ライブ温度分布・撮影 | 調査セッション・計測ポイント | 撮影履歴・エクスポート |
| :---: | :---: | :---: |
| <a href="docs/screenshots/capture.png"><img src="docs/screenshots/capture.png" alt="ライブ温度分布・撮影" width="240"></a> | <a href="docs/screenshots/presets.png"><img src="docs/screenshots/presets.png" alt="調査セッション・計測ポイント" width="240"></a> | <a href="docs/screenshots/history.png"><img src="docs/screenshots/history.png" alt="撮影履歴・エクスポート" width="240"></a> |

## 目的

高解像度のサーモグラフィー写真の撮影ではなく、近接した床・壁・基礎・設備など、比較的大きな対象面の温度分布を繰り返し測定し、後から定量的に比較・分析するための計測器です。MLX90640の32×24画素をすべて保存します。距離が離れるほど細部を識別しにくくなります。空気温度、熱流量、距離は直接測定しません。表面の放射率・反射・計測角度・センサーの状態も測温に影響します。

Webサーバーがセンサー取得・ライブ表示・計測ポイント・調査セッション・撮影・履歴・データ保存・エクスポートを一元管理します。スマートフォンのブラウザだけで操作でき、インターネット接続は不要です。実行環境の記録、初期異常フレームの除外、無効画素の管理も含みます。

## すぐに試す

```sh
python3 app.py --demo
```

ブラウザで http://127.0.0.1:8080/ を開きます。デモデータは実測データと分離されます。デモでは外部Pythonパッケージは不要です。現在のUIは日本語です。

## ハードウェア

センサーはMLX90640共通。Pimoroni PIM366（広角110°×75°）とRaspberry Pi 3 Model B+、Breakout Gardenはリファレンス構成です。v0.1.2で実機計測・Web操作・Wi-Fi切替・停止を確認しました。v0.2.0でも、独立した実行環境の構築、自動テスト26件、実測10フレームの取得、手動起動したWebアプリの動作を確認しました。v0.2.0でのWi-Fi切替・停止・電源再投入の再検証は未実施です。PIM365（55°×35°）や他社のMLX90640搭載基板も電気仕様とBlinkaのI2C環境が適合すれば候補となりますが、実機未検証です。

その他のPiやLinux SBCは対応候補、macOS/Windowsはデモ候補です。ESP32/Pico等への移植はTODOであり、現行Webサーバーをそのまま動かせるわけではありません。

リファレンス環境ではOSでI2Cを有効化し、400kHz、センサー1Hzを初期設定として使用します。

```sh
cp config/sensor.pim366.json sensor.json
python3 scripts/setup_runtime.py
.venv/bin/python scripts/probe_sensor.py --frames 10
.venv/bin/python app.py --host 0.0.0.0 --require-auth
```

`--show-login`で認証情報を確認できます。`http://<装置のIP>:8080/` に接続します。HTTPは信頼できるローカルネットワーク専用です。認証なしで起動する場合も同じ制約があり、接続可能な第三者は保存や有効な装置操作を実行できます。

詳細: [ハードウェア・設定](docs/HARDWARE.md)、[実行環境・検証](docs/RUNTIME.md)。新規インストール専用のセットアップは既存サービスを変更しません。元の環境に上書きせず、新しいディレクトリで試してください。

## データと分析

計測ポイントには立ち位置・方向・距離、調査セッションには日付・時間帯・共通条件を登録します。撮影時の設定をJSONに保存し、後からプリセットを変えても過去の記録は変わりません。履歴からZIPで取得し、`python3 scripts/export_csv.py <ZIP> <出力先>` で撮影単位と全画素のCSVを生成できます。

## v0.2.0

v0.1.2の公開準備版です。製品名・画角・実行環境の固定値・住宅固有の初期プリセットを整理し、新規導入手順を追加しました。新しい計測機能や分析機能は追加していません。詳細は[変更履歴](CHANGELOG.md)・[検証結果](VALIDATION.md)を参照してください。
