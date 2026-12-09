# 拍立得相纸翻盖盒

用 CadQuery 写参数化模型，Bambu Studio 命令行切片，给拓竹 P2S 和 A1 mini 出可直接打印的文件，再配小红书笔记草稿和定价。

现在做到：三个款（mini 20 张、mini 30 张、Square 20 张）建模、几何检查、P2S 和 A1 mini 切片都通过，切片文件逐个核对过开机代码、打印板、热床和出料范围（见 `release/README.md`）；还没有实物打印。下一步是先打 `release/fit_test/` 里的公差试打件，看销子和卡扣的松紧。

## 现成文件

| 路径 | 内容 |
|---|---|
| `release/mini20/` | 主款。`mini20_P2S.gcode.3mf`、`mini20_A1mini.gcode.3mf` 是切好的；`body.stl`、`lid.stl` 是模型 |
| `release/mini30/`、`release/sq20/` | 另外两个款，文件同上 |
| `release/fit_test/` | 公差试打件，深度和 mini20 整盒一样。`fit_r05_*.gcode.3mf` 单套 26～28 分钟；`fit_all3_*` 三套一起 60～63 分钟 |
| `release/img/` | 渲染图：开盖带相纸、五色并排、正面、背面铰链 |

## 结构

盒身和盖子分开打，都不用支撑。背面三节铰链，销子是一段 1.75mm 耗材：盒身两节孔径 1.85 夹住销子，盖子那节孔径 2.10 可以转；销孔是水滴形，尖朝打印时的上方，孔顶不用架空。盖子正面垂下一片卡舌，扣在盒身正面的横向凸棱上。正面压了一张拍立得相片的轮廓，下边白边里是 `mini 20` 字样，字可以改。

| 款 | 外形 宽×深×高 (mm) | 内腔 宽×深 | P2S 用时 / 用料 | A1 mini 用时 / 用料 |
|---|---|---|---|---|
| mini20 | 58.8 × 24.7 × 91.0 | 55.6 × 21.5 | 61 分 / 35.4 g | 70 分 / 35.5 g |
| mini30 | 58.8 × 34.7 × 91.0 | 55.6 × 31.5 | 67 分 / 41.2 g | 76 分 / 41.3 g |
| sq20 | 76.8 × 24.7 × 91.0 | 73.6 × 21.5 | 70 分 / 44.1 g | 80 分 / 44.2 g |

以上都是 0.20mm Standard、Bambu PLA Basic，改成 3 圈墙、15% 填充，Textured PEI 板。深度方向按每张相纸 1.0mm 留位，外加 1.5mm 余量；相纸露出盒身 22mm，盖内顶留 1mm。外形深度不含背面铰链和正面卡舌。

## 怎么跑

环境：`.venv` 指向 `~/.venvs/3DPrintBuiness_XHS`（这块盘是 exFAT，venv 放在盘上装不了包）。重建：

```bash
uv venv --python 3.12 ~/.venvs/3DPrintBuiness_XHS && ln -s ~/.venvs/3DPrintBuiness_XHS .venv
```

```bash
uv pip install --python .venv/bin/python "cadquery>=2.5" "trimesh>=4" networkx shapely rtree scipy numpy
```

重建整个 release（建模、几何检查、两台机器切片、逐项核对，全过才替换）：

```bash
.venv/bin/python tools/build_release.py /tmp/release_stage
```

单独生成一个模型并检查（参数名见 `models/film_box.py` 的 `BoxParams`）：

```bash
.venv/bin/python tools/build_box.py mini20
```

```bash
.venv/bin/python tools/build_box.py mini30 capacity=30 "label=mini 30"
```

切片（`p2s` 或 `a1mini`）。`tools/slice.py` 调用 `tools/bambu_safe.py`：按 Bambu Studio 的规则展开预设（inherits 加 include 模板），切完核对机型、开机代码、打印板、热床温度、出料范围，任何一项不过就退出码 1。`tools/flatten_preset.py` 已弃用，它漏了 include。

```bash
python3 tools/slice.py a1mini out/mini20_A1mini.gcode.3mf out/mini20/body.stl out/mini20/lid.stl
```

渲染：

```bash
.venv/bin/python tools/render.py out/mini20/img/x.png out/mini20/body_asm.stl:#a9b99c out/mini20/lid_asm.stl:#a9b99c
```

`out/` 是中间产物，不进仓库。

## 检查项

`tools/build_box.py` 每次都会算这些，写进 `check.json`：

- 盒身、盖子各是一个有效实体，导出的网格闭合（CadQuery 在圆角交汇处会留零面积三角形，脚本里已清掉）
- 盖子闭合时和盒身零重叠
- 盖子从 10° 翻到 120°，每 10° 和盒身求交，都是零
- 相纸占位体和盒身、盖子都不重叠
- 两件都能放进 A1 mini 的 180mm 平台

另外单独查过 0.5°～8° 的合盖过程：只在 1°～3° 时卡舌和凸棱有干涉，位置在凸棱上，最大 0.7 mm³，这就是扣上的那一下。
