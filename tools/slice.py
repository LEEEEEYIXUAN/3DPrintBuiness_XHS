"""切片入口：调用 tools/bambu_safe.py，切完逐项核对，核对不过就退出码 1。

用法: .venv/bin/python tools/slice.py <a1mini|p2s> <输出.gcode.3mf> part1.stl [part2.stl ...]
也可以 python3 运行，只用标准库。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bambu_safe import slice_models  # noqa: E402


def run(printer: str, out_3mf: str | Path, parts: list[str | Path]) -> dict:
    r = slice_models(printer, [Path(p) for p in parts], Path(out_3mf))
    si = r.get("slice_info", {})
    # 本机 Bambu Studio 2.9.1 不带 --outputdir 时不写 result.json，用时和克数从 slice_info 取
    if "print_time_min" not in r and si.get("prediction"):
        r["print_time_min"] = round(int(si["prediction"]) / 60.0, 1)
    if "filament_g" not in r and si.get("weight"):
        r["filament_g"] = round(float(si["weight"]), 1)
    checks = r.get("safety", {}).get("checks", {})
    r["ok"] = bool(r.get("ok")) and bool(checks) and all(checks.values())
    return r


if __name__ == "__main__":
    printer, out, *parts = sys.argv[1:]
    res = run(printer, out, parts)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(0 if res["ok"] else 1)
