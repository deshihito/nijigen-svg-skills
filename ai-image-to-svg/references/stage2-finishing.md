# 第2段（成立）仕上げガイド

第1段（中和）は引き算によってAI生成感（過剰ディテール・階調の泥・線の論理破綻）を取り除き、描画方式の統一された安定した構造を作る工程である。情報量の上限は原画であり、線画としては整っていても照り・目の装飾・境界の抜け感といったチャネルが落ちた状態になる。

**第2段（成立）** は、検証ゲートを通過した第1段の安定した構造の上に、絵として成立させるための「設計された足し算」と「選択的な境界開き」を積む工程である。

## 原則

1. **前段の泥を持ち込まない**：第2段の入力は必ず第1段の検証ゲート通過済みの画像とする。原画から直接第2段へ飛ばない。
2. **照りは平たい形として設計する**：グラデーションやエアブラシではなく、明確な輪郭を持つ平たい形（髪の照り帯、面の光沢形）として足す。実測上、この方法なら文法は壊れずAI感も戻らない。
3. **配置を生成の自由に任せない**：照り帯の流れ・幅・本数、目の装飾要素は測定できる形で指定する。無指定だと照り帯が髪の流れを外れ、目が小さくドリフトする。
4. **ベクター味の除去は2チャネルで行う**：
   - **境界の選択的開き**：すべての領域を線で閉じる第1段の文法は「ベクター味」の原因になる。隣接色の明度差で十分に分離できる箇所（髪の照り帯の縁、頬の境界、光が当たる側の輪郭の一部など）だけ線を開き、色差で示唆する。
   - **線幅の深度グレード**（ラスター側）：均一な線幅を `scripts/depth_line_grade.py` で奥行きに応じて3段階以上に変化させる（概念10）。

## 第2段プロンプト雛形（第1段のフラット画像を添付して実行）

```text
Refine this clean flat vector-style illustration while STRICTLY preserving
its silhouette, pose, proportions, face geometry, and flat coloring grammar.
Do NOT re-introduce painterly gradients, airbrush shading, noise, or stray
hair strands.

Additions (flat designed shapes only):
- Hair highlights: add ONE crisp flat highlight band following the curve of
  the bangs/crown ([本数・幅・色を指定、例: 3 crisp angular geometric wedges
  in pale lavender #e8dcff, no soft edges, no outline around the highlight]).
- Eyes: enhance the iris with [構造を指定、例: 2 stepped flat tones + 1
  sharp crescent lower reflection + 2 crisp white circular catchlights].
  Keep the EXACT eye size, eye opening %, and viewer's left/right asymmetry.
- Selective open boundaries: remove the dark outline ONLY along [色差で
  分離できる箇所を指定、例: the outer edge of the hair highlight band and
  the light-facing edge of the nose/cheek shadow]; keep crisp closed outlines
  everywhere else.

Strict constraints:
- Keep the exact [KEY COLOR] solid background edge to edge.
- Do NOT shrink or drift the eyes. Do NOT alter the mouth structure.
- Every added shape must be a flat, clean, traceable vector-like shape.
```

## 納品形式による第2段の分岐

| 納品形式 | 陰影・仕上げの扱い | 推奨パイプライン |
|---|---|---|
| **SVG（編集可能ベクター）** | 照り・影はすべて平たい形として設計し、トレースでパス化 | 第1段 →（任意で第2段再生成）→ `trace_and_measure.py` → `adjust_svg_colors.py` / `patch_svg_region.py` → `remove_background.py` → `clean_svg.py` |
| **透過PNG（ラスター納品）** | フラット構造を確定させた後、線幅深度グレードと原画輝度場の乗算陰影を別パスで後付け（失敗しても構造は無傷） | 第1段（キー色背景）→（任意で第2段）→ `depth_line_grade.py` → `apply_shading.py --bg transparent`（または `remove_background.py`） |

## 第2段の検証ゲート

第1段のゲート（原画照合・左右・口構造・発明禁止）に加え、次を確認する：

1. **第1段との構造一致**：目の大きさ・位置・顔の輪郭がドリフトしていないか（`verify_gate.py --original orig.jpg --redraw stage1.png` で並置確認）。
2. **文法の非崩壊**：グラデーションや泥状の階調が復活していないか。SVG納品ならトレース後のパス数が予算内に収まっているか。
3. **照り・開いた境界の整合**：照り帯が髪の房の流れに沿っているか、境界を開いた箇所が隣接色と溶けて潰れていないか。
