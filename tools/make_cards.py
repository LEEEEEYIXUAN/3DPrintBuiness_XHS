"""生成放在盒子里的相纸模型（只用于渲染），白边和画面分成两个 STL 方便上色。

用法: .venv/bin/python tools/make_cards.py <outdir> [key=value ...]  # 参数同 BoxParams
"""
import sys
from pathlib import Path

import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from models.film_box import BoxParams  # noqa: E402

out = Path(sys.argv[1])
kw = dict(a.split("=", 1) for a in sys.argv[2:])
kw = {k: (int(v) if k == "capacity" else v) for k, v in kw.items()}
p = BoxParams(**kw)
fw, fh = p.film_wh
n = min(p.capacity, 14)
t = 0.8
gap = (p.capacity * p.sheet_t) / n
border, image = [], []
for i in range(n):
    y = p.wall + p.depth_clear / 2 + i * gap
    x = p.wall + p.side_clear
    z = p.floor + (0.6 if i % 3 == 1 else 0.0)
    b = trimesh.creation.box(extents=(fw, t, fh))
    b.apply_translation((x + fw / 2, y + t / 2, z + fh / 2))
    border.append(b)
    # 画面区：mini 46x62，上 6 下 18；其他按比例
    iw, ih = fw - 8, fh - 24
    im = trimesh.creation.box(extents=(iw, 0.1, ih))
    im.apply_translation((x + fw / 2, y - 0.03, z + 18 + ih / 2))
    image.append(im)
out.mkdir(parents=True, exist_ok=True)
trimesh.util.concatenate(border).export(out / "cards_border.stl")
trimesh.util.concatenate(image).export(out / "cards_image.stl")
print(out)
