# トレース後調整・背景削除の詳細仕様（手順5〜6）

数値で決められる調整は再生成せず、決定スクリプトで処理する（概念7）。
同じパッチを重ねて汚れた場合は、ベースのSVGから組み直す（補修の規律）。

## 1. 色の監査と数値置換（`scripts/adjust_svg_colors.py`）

- まずパレットと面積シェアを監査し、隣接部位との関係（概念5）を確認する：
  ```bash
  python3 scripts/adjust_svg_colors.py traced.svg --inspect
  ```
- 目標RGBが分かっている場合は一括置換する（近傍ノイズ色を含む場合は `--tolerance` を指定）：
  ```bash
  python3 scripts/adjust_svg_colors.py traced.svg colored.svg --map "#e8b49a=#f2c8b0" --tolerance 20
  ```
- **肌色など生成の色ブレ補正**：参照画像と成果物で同じ部位（頬など）の中央値を実測し、ズレたチャネルだけ寄せる。`--shift` を付けるとグラデーション／複数影段の相対差を保ったまま色相偏りだけ補正できる：
  ```bash
  python3 scripts/adjust_svg_colors.py traced.svg colored.svg \
    --match-region ref.png 120,180,40,40 --target-color "#e8b49a" --tolerance 30 --shift
  ```

## 2. 鼻の2タイプ仕様（`scripts/patch_svg_region.py add-nose`）

閾値で落ちた鼻は生成側で入れ直さず、コード側で後足しする。先に原画がどちらのタイプかを見分ける：

| タイプ | 情報チャネル | 形状・色 | サイズ・位置の基準 | よくある失敗 |
|---|---|---|---|---|
| **点タイプ** (`dot`) | 線チャネル | 丸点ではなく**顔の軸（両目を結ぶ線の垂線）に沿った小さな雫形**。色は線画色 | 「見える最小」が基準。顔幅の**2％以下**。ラスターに印があれば実測座標、無ければ顔全体の印象で配置 | 丸点→ほくろ化／2％超→影化／高彩度→赤鼻化 |
| **影タイプ** (`shadow`) | 階調チャネル | **肌影色の柔らかい染み**（低不透明度＋ぼかし） | 目・口のランドマークからの比率転写で配置 | 線画色で描く→絆創膏化／影ゼロ文法で必ず消失 |

```bash
# 点タイプ（--face-width を渡すと 2% 超過を警告）
python3 scripts/patch_svg_region.py add-nose base.svg out.svg \
  --type dot --x 512 --y 430 --size 7 --color "#2b1d1d" --angle -5 --face-width 420

# 影タイプ
python3 scripts/patch_svg_region.py add-nose base.svg out.svg \
  --type shadow --x 512 --y 430 --size 12 --color "#c99684" --opacity 0.25
```

チーク（斜線ハッチング）の後足しは `add-blush` を使う（ベタ面はシール化するため禁止）：

```bash
python3 scripts/patch_svg_region.py add-blush base.svg out.svg \
  --x 430 --y 460 --width 36 --strokes 3 --color "#d97a86"
```

## 3. 領域別の重ね合わせ復旧（`scripts/patch_svg_region.py overlay`）

近接色統合や同色レイヤー氾濫で落ちた部位だけを復旧する定石（概念5）：

1. 落ちた部位だけをクロップし、`trace_and_measure.py --preset loose` で再トレースする。
2. 切り出し領域の大半を覆う全面レイヤーパスは背景ごと持ち込んで矩形に蓋をするため、**必ず除外**する（`--max-area-ratio 0.65` が自動除外）。
3. 特徴色＋小面積のパスだけを元SVG座標系へ重ねる：
   ```bash
   python3 scripts/patch_svg_region.py overlay base.svg crop_loose.svg patched.svg \
     --offset 240,180 --scale 1.0 --max-area-ratio 0.65 --exclude-color "#00ff00"
   ```

## 4. 中核パーツ（目など）の移植と失敗条件

全体の描き直しでは、目など本人性の中核パーツが様式の標準形へ置き換わりやすい。保持するには該当パーツだけをクロップして個別に描き直し・トレースし、全体へ移植する。ただし移植は不安定なため、以下の実測失敗条件を必ず守る：

1. **肥大化前提の縮小**：クロップ内ではパーツが主役に育ち、相対サイズと装飾密度が上がる。移植時に実寸へ縮小（`--scale < 1.0`）する前提で設計する。
2. **クロップ余白の最小化**：眉や額がクロップに入ると断片が移植先へ紛れ込む。パーツ本体だけにクロップを絞り、選別時も虹彩と交差しないパスを除外する。
3. **振動の禁止**：パス選別条件をいじって直す反復は振動しやすい（1箇所直すと別部位が壊れる）。悪化したらパッチを重ねず、移植前の版へ戻す。

## 5. 文字の活字化とSVG整理（`scripts/clean_svg.py`）

- 吹き出し等の内側を無地にしてトレースした後、`<text>` 要素として実測位置へ配置する（概念2）。
- 納品前に `viewBox` 正規化・極小ノイズ除去・Z順維持の色別 `<g>` グルーピングを行うと、デザインツールでの編集性が大きく向上する：
  ```bash
  python3 scripts/clean_svg.py patched.svg clean.svg \
    --min-bbox-area 4.0 --group-by-color \
    --add-text "セリフ|320,140|28|#1a1a1a|sans-serif"
  ```
- トーン表現が必要な場合は、ベタ面を `<pattern>` のドット塗りに差し替えるとパス数を増やさずに濃淡をパラメータ化できる。

## 6. 背景削除（`scripts/remove_background.py`）

最終形は**背景を削除し、主題のみを透過で納品するのが既定**である。背景込みが必要な場合だけ明示に従って残す。

- **SVG（透過納品時は `--hierarchical cutout` 必須）**：`vtracer` 既定の `stacked` モードでは下敷きベースパスが残るため、キー色パスを削除すると下敷きが露出する。透過SVGを作る場合は `trace_and_measure.py --hierarchical cutout` でトレースしてから `remove_background.py` を実行する（四隅の高彩度キー色を自動検出するが、`--key-color "#00ff00"` 明示が最も確実）。
  ```bash
  python3 scripts/trace_and_measure.py flat.png traced.svg --hierarchical cutout --path-precision 1
  python3 scripts/remove_background.py traced.svg final.svg --tolerance 150
  ```
- **ラスター**：キー色族＋連結成分で外周と囲まれ背景を透過し、極小孤立ゴミ（背景モチーフ残骸）を除去、境界1pxをデフリンジして透過PNG出力する。
  ```bash
  python3 scripts/remove_background.py flat.png final.png --tolerance 110 --defringe 1
  ```
- **逆向き崩壊への対処（概念9）**：主題自体が背景色を含む絵（白い服×白背景など）では、主題の一部が背景と同一視されて消える。この場合はトレースではなく、ピクセルマスクから主題輪郭を実測抽出して本体を敷き直す。
