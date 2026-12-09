"""已弃用，不要再用它切片。切片改用 tools/bambu_safe.py（tools/slice.py 已经接好）。

弃用原因：这里只沿 inherits 展开，没有合并 include 引用的开机/结束/换层 G-code 模板，
也没有设置 curr_bed_type。用它切出来的文件会带通用父预设的开机代码（"G0 Z20 F9000"），
A1 mini 上 Y 会走到 265 撞框，打印板变成 Cool Plate 35°C。

原说明：把 Bambu Studio 系统预设沿 inherits 链展开成一个完整 JSON。

用法:
  python tools/flatten_preset.py machine "Bambu Lab P2S 0.4 nozzle" out/machine.json
  python tools/flatten_preset.py process "0.20mm Standard @BBL P2S" out/process.json
  python tools/flatten_preset.py filament "Bambu PLA Basic @BBL P2S" out/filament.json
"""
import json
import sys
from pathlib import Path

PROFILE_ROOT = Path("/Applications/BambuStudio.app/Contents/Resources/profiles/BBL")


def index(kind: str) -> dict:
    table = {}
    for p in (PROFILE_ROOT / kind).rglob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(d, dict) and "name" in d:
            table[d["name"]] = d
    return table


def flatten(kind: str, name: str) -> dict:
    table = index(kind)
    chain = []
    cur = name
    while cur:
        if cur not in table:
            raise SystemExit(f"找不到预设: {kind}/{cur}")
        chain.append(table[cur])
        cur = table[cur].get("inherits", "")
    merged = {}
    for d in reversed(chain):
        merged.update(d)
    merged.pop("inherits", None)
    merged["name"] = name
    merged["from"] = "system"
    merged.setdefault("type", kind)
    return merged


if __name__ == "__main__":
    kind, name, out = sys.argv[1:4]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(flatten(kind, name), ensure_ascii=False, indent=2), encoding="utf-8")
    print(out)
