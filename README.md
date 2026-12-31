# フォントプレビュー

`fonts/` に置いたフォントを一覧・試し組みし、コメントを残すためのWebページ。
Flask + fontTools + SQLite。画面は素のHTML/CSS/JS(ビルド不要)。

- 公開: `sudo bash deploy/setup.sh`(systemdの`font-preview`として常駐し、nginxの`/fonts/`に載る)
- app.pyかfontinfo.pyを変更したら `sudo systemctl restart font-preview`。`static/`は再読み込みだけで反映
- ログ: `journalctl -u font-preview`
- 手元で起動(常駐中は`PORT=8097`などを付ける): `.venv/bin/python app.py` → http://127.0.0.1:8096/
- アプリ自体にログイン機能は無い。Cloudflare Accessなど、認証のある経路の内側で使うこと
- テスト: `.venv/bin/python tests/test_app.py`

## フォントの置き場所
`fonts/`(サブフォルダ可)に ttf / otf / ttc / otc / woff / woff2 を置き、画面の「更新」を押す。
別の場所を使うなら `FONT_DIR=/path/to/fonts` を付けて起動する。
1つも無い間は `sample/` のNoto Sans JP(SIL OFL 1.1)を表示する。

## コメント
`data/fonts.db` に保存する。バックアップはこのファイルをコピーする。`data/` のほかのファイルは消しても作り直される。

- ファイルのパスに結び付くので、同じ名前で上書きすればバージョンが変わっても残る。
- 古いファイルを消して別名で置いた場合は、PostScript名が同じなら引き継ぐ。
- 引き継ぎ先が決まらないコメントも消えず、一覧の下に表示される。

## 表示の決まり
- 仮名の9割以上があれば日本語、英字だけなら英文、記号が主体なら記号一覧、ほかの文字体系が主体なら多国語を最初に開く。
- 波線付きの字は、そのフォントに無いため代替フォントで出ている字。

## 不備のあるフォント
ブラウザが読み込みを拒んだフォントは、文字と字形の対応表(cmap)を作り直し、位置表(loca)の終端の欠けを補った表示用コピーを `data/faces/` に作って表示し、
画面に「補正して表示しています」と出す。元のファイルは変更しない。補正しても読めなければ代替フォントで表示し、その旨を出す。

## コードタブの判定
- 等幅かどうかは、字送りの値から判定する(可変フォントは初期値の太さ・幅で判定)。
- `\` の形と `0` の印の有無は輪郭からの推定。画面の字形で最終確認する。
- 「まったく同じ字形」は輪郭が一致する組だけ。似ているが少し違う字は出ない。

## 文章の出典
`static/samples.json` に収録。「吾輩は猫である」「銀河鉄道の夜」は青空文庫、
Alice's Adventures in Wonderland はProject Gutenberg(パブリックドメイン)、
多国語は世界人権宣言 第1条(Unicode UDHRプロジェクト)。

## 環境の作り直し
`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`

## ライセンス
MIT License(`LICENSE`)。ただし `sample/` のNoto Sans JPはSIL Open Font License 1.1(`sample/OFL.txt`)、
`static/samples.json` の文章は上記の各出典による。
