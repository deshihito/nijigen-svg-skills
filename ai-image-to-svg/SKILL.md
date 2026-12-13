---
name: ai-image-to-svg
description: AI生成イラスト（二次元絵）を編集可能なSVG（または透過PNG）へ変換するときに使う。生成モデルによる描き直し、機械トレース、コード側調整の3段分業を、4層構造（定義・手順・ツール・検証）と10の包括概念で運用する。ルーティング、部位ごとの数値予算、固定設定トレース、原画照合・構造計測の検証ゲート、背景削除・色数値補正・領域復旧・小パーツ後足し・SVG整理まで。
---

# AI絵 → SVG 変換

AI絵をSVGにする作業は、3つの異なる変換の連鎖である。各変換には「得意な正確さ」があり、概念を理解していれば個別ケースへの対処はそこから導ける。

ただし作業の本体はSVG化そのものではなく、**描き直しによるAI生成感の中和**である。AI生成感の正体はディテールの過剰と不整合（意味のない小装飾、階調の泥、線の論理のなさ）であり、文法を課した描き直しはそれをそぎ落として「描画方式の統一された絵」に置き換える。SVGはその先の出口の一つにすぎず、評価軸はパス数より先に「AIに見えないか」にある。

## 4層構造

- **定義層**：`references/generation-routes.md`（型 `ShapeClass` / `Route` / `ElementKind`、失敗モード `PRIMITIVE_COLLAPSE`、ルーティング表、カバレッジ表）
- **手順層**：本ファイルの手順0〜8、および詳細リファレンス（`references/redraw-prompt.md`、`references/post-trace-adjustments.md`、`references/stage2-finishing.md`）
- **ツール層**：`scripts/` 配下の決定スクリプト群（トレース、構造計測、検証シート、背景削除、色置換、領域復旧・小パーツ追加、SVG整理、深度線幅グレード、第2層PNG陰影）
- **検証層**：手順4の検証ゲート（原画照合＋SVGレンダリング目視＋構造計測）

## 概念

### 1. 描き直しは編集ではなく再生成である
画像モデルは元の絵を加工せず、様式カテゴリと題材から毎回新しく生成する。
- **無指定の次元は様式の標準形で埋まる**。目の開き具合、表情の癖、構図の収まり、色の濃さなど、保持したい性質は例外なく明示的に固定する。
- **様式は連続量ではなくカテゴリである**。簡略化を強めるとある点で別様式（イラスト→マスコット等）へ切り替わる。
- **形容詞は拘束力を持たない**。「simple」「半分くらい」は標準形に負ける。拘束は測定できる単位（個数、％、色値、階調数）で書く。
- **生成の精度は毎回ブレる**。ブレは生成段に閉じ込め、後段は決定的に保つ。色や位置のずれを再生成で直そうとしない。

### 2. 情報はチャネルに分かれて宿る
絵の情報は輪郭（シルエット）、内部線、階調の段差、色、文字の独立チャネルに分かれる。
- 本人性が宿るチャネルを消すと本人性も消える。着手前に本人性の所在を見極める。
- **文字は図形ではなく記号列である**。パス化せず `<text>` として持つ（手順5）。
- **環境光は色チャネルに混ざる**。色付き照明の肌は描き直し段階で通常の局所色へ翻訳する。
- **密度・質感そのものが内容の絵**はこのスキルの対象外（別作品として描き直す判断）。

### 3. コストは「要素数 × 要素あたりの境界の複雑さ」で決まる
簡略化が効くのは内部の複雑さが支配項のときだけ。要素数そのものが支配項なら着手しない。**線の細さと軽さは別軸**であり、細線指定は要素数を増やして逆に重くなる（実測：同一題材で太線83パス vs 細線609パス）。

### 4. 予算は全体ではなく部位へ配分する
本人性を担う部位に予算を集中し、残りから削る。配分は測定できる単位（房の数、階調数、露出割合）で書く。

### 5. 下流の閾値が、上流の描き方を決める
トレーサは近い色を統合し小さい領域を捨てる。残すものは閾値より大きく・濃く描き、色は隣接部位との明度差で分離する。
- **固定設定は常に安全側ではない**。近接色で全面崩壊したら `--preset strict` で再トレースする。
- **同色の隣接領域は境界を越えて氾濫する**ことがある。復旧はクロップ再トレースから全面レイヤーを除外して特徴色＋小面積パスだけを重ねる（`scripts/patch_svg_region.py overlay`）。

### 6. 検証は最終形で行う
合格は変換をまたいで持ち越せない。各工程の出力をレンダリング画像で目視し、数値で計測して初めて判定する。

### 7. 正確さの種類で担い手を分ける
- **意味の判断**（何を残し捨てるか）→ 画像モデル
- **機械的な変換**（輪郭のパス化）→ トレーサ
- **数値の正確さ**（色値、小パーツ、文字列、背景削除）→ 決定コード

| 対象の型 `ShapeClass` | 許可ルート `Route` | 禁止とその失敗モード |
|---|---|---|
| `geometric` | `direct_code` 可 | — |
| `organic` | `raster_redraw_trace` 必須 | `direct_code` → `PRIMITIVE_COLLAPSE` |
| `typographic` | `<text>` としての `direct_code` のみ可 | パス化 → 文字チャネル喪失 |
| `mixed` | 部位ごとに上記を適用 | 全体を1ルートに潰すこと |

### 8. 目標の塗りは「影を形で描く」文法である
- **線が境界を決め、塗りは面を埋める**。すべての領域を線で閉じ、横顔の鼻などの凹凸も線として明示する（実測：境界明示で復旧ゼロ・302パス、未明示は約1,200パス）。
- **影は既定なし**（各部位ベース1色）。形が情報を運ぶ場所だけ1色、設計された形として足す。
- **分離は配色（明度差）で担保する**。既にこの文法で描かれた絵は描き直し不要で直接トレースが最適。

### 9. 分離はキー色で設計する
主題に無い単一色（既定：グリーン、緑系主題ならマゼンタ）で背景を統一して描かせる。キーイングは色の族で行い、背景モチーフは別レイヤー合成とする。主題が背景色を含む逆向き崩壊の対処は `references/post-trace-adjustments.md` を参照。

### 10. 線の太さは深度のチャネルである
均一な線幅はベクター味の一因。単眼深度推定で線を深度帯に分け、遠い線を削り近い線を太らせる処理をラスター側で決定的に行える（`scripts/depth_line_grade.py`）。

---

## 手順

### 0. ルーティング（定義層の適用）
入力：対象（全体または部位）。出力：部位ごとの `ShapeClass` と `Route`。
1. `references/generation-routes.md` の判定条件と precedence 規則で部位ごとの `ShapeClass` を決める。
2. ルーティング表で `Route` を決める。`organic` 部位への `direct_code` 指定は成果物を作る前に `raster_redraw_trace` へ差し替える。

### 1. 分解
チャネルごと（概念2）に「保持するもの（測定可能な単位）」「捨てるもの」「コピー部位 vs 輪郭・色のみ参照部位」を決め、支配項（概念3）を判定する。

### 2. 描き直し（画像生成）
`references/redraw-prompt.md` のテンプレートに元絵を添付して生成する。
- 冒頭で「新規描画・ポスタリゼーション禁止」を明示し、非対称特徴は **viewer's left / right**、口は型、発明禁止を明記する。
- 文法と予算は別軸なので必ず両方を指定する。様式参照画像を使う場合は内容漏れの許容可否と目的（軽さ優先 vs 質優先）を判断する。
- 背景分離が必要ならキー色単色背景を指定する（概念9）。

### 3. トレース（機械処理）
`scripts/trace_and_measure.py` で固定設定トレース＋計測を行う（vtracer 0.x / 1.x 両対応、`--render` はアスペクト比維持）：

```bash
python3 scripts/trace_and_measure.py input.png output.svg \
  --preset default --render preview.png --baseline orig_direct.svg
```

固定既定値（`default`）：`filter_speckle=16, color_precision=5, layer_difference=24, corner_threshold=60, length_threshold=6.0, splice_threshold=45, path_precision=2, mode=spline, colormode=color`。近接色で崩壊した場合は `--preset strict`、領域復旧クロップには `--preset loose` を使う。

### 4. 検証ゲート
`scripts/verify_gate.py` で並置比較シートと構造計測レポートを一括出力し、以下をすべて確認する：

```bash
python3 scripts/verify_gate.py output.svg \
  --original orig.jpg --redraw flat.png --baseline orig_direct.svg \
  --sheet gate.png --json gate_report.json
```

- **原画照合（必須）**：非対称特徴の左右、口の構造（開閉・歯・内側色）、原画に無い要素の発明がないか。
- **SVGレンダリング目視（必須）**：顔パーツ生存、隣接色の分離、同色レイヤー氾濫の有無、文字欠けの有無。
- **構造・コスト計測（必須）**：`primitive_ratio` / `bezier_path_ratio` / `bezier_cmd_ratio`（`scripts/measure_svg_structure.py`）および元絵直接トレース比のパス数・バイト数を記録する。

### 5. コード側の調整（トレース後）
詳細仕様・失敗条件・コマンド例は `references/post-trace-adjustments.md` を参照。
- **色監査・数値置換・頬中央値補正**：`scripts/adjust_svg_colors.py`
- **領域別重ね合わせ復旧・鼻（点/影2タイプ）・チーク挿入**：`scripts/patch_svg_region.py`
- **viewBox正規化・微小ノイズ除去・色別`<g>`グルーピング・`<text>`挿入**：`scripts/clean_svg.py`
- 補修を重ねて汚れたらパッチを足さず、ベースSVGから組み直す。

### 6. 背景削除（デフォルト）
最終形は背景を削除して透過で納品するのが既定（明示がある場合のみ背景を残す）：

```bash
python3 scripts/remove_background.py clean.svg final.svg
# ラスター透過（連結成分＋デフリンジ）
python3 scripts/remove_background.py flat.png final.png --defringe 1
```

### 7. 線幅の深度グレード（任意、ラスター後付け）
背景削除前のキー色背景フラットラスターへ適用する（Depth Anything V2 Small ONNX を別途取得）：

```bash
python3 scripts/depth_line_grade.py flat.png graded.png \
  --model da2_small.onnx --bands 3 --shave-layers 1 --grow-layers 1 \
  --debug-crop grade_crop.png
```

前後拡大cropで近い線の太化・遠い線の細化・ベタ面内部の無変化・顔の印象維持を確認する。

### 8. 第2層：PNG陰影（任意、ラスター納品時）
原画の輝度場をフラット描き直しラスターへ滑らかな乗算で転写する（SVGレンダリングを土台にしない）：

```bash
python3 scripts/apply_shading.py orig.jpg flat.png shaded.png \
  --recipe standard --bg transparent
```

照明が極端で白飛びする場合は `--recipe soft` を選ぶ。

---

## 到達点と第2段（成立）

手順0〜6は**第1段（中和）**であり、トレース可能なフラット絵と検証済みSVGを作る工程である。その先に、照りを平たい形として足し・色差で分離できる境界を選択的に開く**第2段（成立）**を積める。第2段の設計・プロンプト雛形・納品形式別の分岐は `references/stage2-finishing.md` を参照。変換実例は `examples/` とリポジトリの `README.md` に収録している。

## Finding more capabilities

- ルーティング型定義・失敗モード・実測ベースライン・カバレッジ表：`references/generation-routes.md`
- 描き直しプロンプト雛形・較正済み既定値・ずれ対処表：`references/redraw-prompt.md`
- トレース後調整（色補正・鼻2タイプ・移植失敗条件・背景削除）の詳細：`references/post-trace-adjustments.md`
- 第2段（成立：平たい照り・境界の選択的開き・納品形式別パイプライン）：`references/stage2-finishing.md`
- 決定スクリプト一覧：`scripts/`（`trace_and_measure.py`, `measure_svg_structure.py`, `verify_gate.py`, `remove_background.py`, `adjust_svg_colors.py`, `patch_svg_region.py`, `clean_svg.py`, `depth_line_grade.py`, `apply_shading.py`）
- 依存パッケージ一覧とテスト実行方法：リポジトリルートの `pyproject.toml` および `tests/`
