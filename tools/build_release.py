"""重建 release/ 里的全部模型和切片文件。

用法: .venv/bin/python tools/build_release.py <暂存目录>

先在暂存目录里生成 STL、切片、逐项核对；全部通过才复制进 release/，有一项不过就退出码 1，release/ 不动。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from slice import run as slice_run  # noqa: E402

PY = str(ROOT / ".venv/bin/python")

# 整盒：名字 → build_box.py 参数
BOXES = {
    "mini20": [],
    "mini30": ["capacity=30", "label=mini 30"],
    "sq20": ["film=instax_square", "label=square 20"],
}

# 公差试打件只缩宽度和高度（film=test：30×20），深度方向的参数（capacity、sheet_t、depth_clear、wall）
# 必须和 mini20 整盒一样。深度变浅时铰链轴离卡舌更近，卡舌合盖时顺着弧线往外让，
# 卡扣量会变小（8 张深度时合盖重叠只有整盒的约 1/5），试出来的手感不能直接套到整盒上。
FIT_COMMON = ["film=test", "expose=10.0", "frame=False", "label_z=4.0", "label_size=3.5", "side_knuckle_w=9.0"]
FITS = {f"fit_r0{i}": FIT_COMMON + [f"ridge_h=0.{i}", f"label=0.{i}"] for i in (4, 5, 6)}

PRINTERS = (("a1mini", "A1mini"), ("p2s", "P2S"))


def build(name: str, args: list[str]) -> dict:
    r = subprocess.run([PY, str(ROOT / "tools/build_box.py"), name, *args], capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        raise SystemExit(f"{name} 建模失败:\n{r.stderr[-2000:]}")
    return json.loads((ROOT / "out" / name / "check.json").read_text())


def geom_ok(ck: dict) -> list[str]:
    bad = [k for k, v in ck.items() if (k.endswith("_valid") or k.endswith("_watertight") or "_fits_" in k) and v is not True]
    bad += [k for k in ("closed_overlap_mm3", "film_vs_body_mm3", "film_vs_lid_mm3") if ck[k] != 0]
    if ck["max_free_open_deg"] < 120:
        bad.append("max_free_open_deg")
    return bad


def main():
    stage = Path(sys.argv[1]).resolve()
    stage.mkdir(parents=True, exist_ok=True)
    rows, files = [], {}

    for name, args in {**BOXES, **FITS}.items():
        rep = build(name, args)
        bad = geom_ok(rep["checks"])
        if bad:
            raise SystemExit(f"{name} 几何检查不过: {bad}")
        print(name, "几何检查通过", "outer_d", rep["params"]["outer_d"], flush=True)

    jobs = []
    for name, label in (("mini20", "mini 20 张（盒身+盖）"), ("mini30", "mini 30 张（盒身+盖）"), ("sq20", "Square 20 张（盒身+盖）")):
        for pr, tag in PRINTERS:
            jobs.append((f"{name}/{name}_{tag}.gcode.3mf", pr, label, [f"out/{name}/body.stl", f"out/{name}/lid.stl"]))
    for pr, tag in PRINTERS:
        jobs.append((f"fit_test/fit_r05_{tag}.gcode.3mf", pr, "公差试打件 r0.5（盒身+盖）", ["out/fit_r05/body.stl", "out/fit_r05/lid.stl"]))
        jobs.append((f"fit_test/fit_all3_{tag}.gcode.3mf", pr, "公差试打件 r0.4/0.5/0.6 三套",
                     [f"out/fit_r0{i}/{p}.stl" for i in (4, 5, 6) for p in ("body", "lid")]))

    for rel, pr, label, parts in jobs:
        out = stage / rel
        r = slice_run(pr, out, [ROOT / p for p in parts])
        sf = r.get("safety", {})
        row = dict(file=rel, printer=r.get("printer"), label=label, min=r.get("print_time_min"), g=r.get("filament_g"),
                   first=sf.get("expect", {}).get("start_gcode_first_line", ""), bed=sf.get("bed_temps_in_gcode"),
                   bbox=sf.get("extrusion_bbox"), thumb=r.get("has_thumbnail"), checks=sf.get("checks"),
                   ok=bool(r.get("ok")) and bool(r.get("has_thumbnail")), log_errors=r.get("log_errors"))
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    (stage / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    if not all(r["ok"] for r in rows):
        print("有文件核对不过，release/ 没有改动")
        sys.exit(1)

    # 全部通过，替换 release/
    rel = ROOT / "release"
    for name in BOXES:
        for f in ("body.stl", "lid.stl", "check.json"):
            shutil.copy2(ROOT / "out" / name / f, rel / name / f)
    for name in FITS:
        for f in ("body", "lid"):
            shutil.copy2(ROOT / "out" / name / f"{f}.stl", rel / "fit_test" / f"{name}_{f}.stl")
    for r in rows:
        shutil.copy2(stage / r["file"], rel / r["file"])
    print("ALL_OK，release/ 已更新")


if __name__ == "__main__":
    main()
