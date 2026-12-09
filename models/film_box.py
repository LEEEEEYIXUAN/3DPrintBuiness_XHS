"""拍立得相纸翻盖收纳盒（参数化，CadQuery）。

结构：盒身 + 翻盖，背面三节铰链，用一段 1.75mm 耗材当销轴；
盖子正面下垂一片卡舌，扣在盒身正面的横向凸棱上。

坐标：X 宽，Y 深（Y=0 是正面），Z 高。盒身顶面在 Z=body_h。

这份最早在 Mac 上写成（分支 mac-film-box）。合进主流程时的改动：
- 加了三个可选参数：film_w/film_h（直接给相纸尺寸，不查 FILM 表）、font_path（刻字用仓库自带字体，Mac 和云端刻出来一样）；
- 铰链块的竖直段从固定 1mm 改成至少 r·(√2−1)+0.1（r=3.2 时 1.43mm），圆柱不再从 45° 斜面鼓出来；
- 销孔默认改成水滴形（pin_teardrop），横着打的小孔顶上不再架空塌小，紧配合的盒身孔尺寸更准。
流水线接口在 model_tab.py。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict, field

import cadquery as cq


# 常见相纸尺寸（宽 x 高，mm），厚度按单张 1.0mm 估，偏保守
FILM = {
    "instax_mini": (54.0, 86.0),
    "instax_square": (72.0, 86.0),
    "instax_wide": (108.0, 86.0),
    "polaroid_go": (54.0, 66.6),
    "test": (30.0, 20.0),         # 公差试打件：只保留铰链和卡扣那一段，缩窄省料
}


@dataclass
class BoxParams:
    film: str = "instax_mini"
    film_w: float = 0.0           # >0 时直接用 film_w × film_h，不查 FILM 表
    film_h: float = 0.0
    font_path: str | None = None  # 刻字字体文件；None = 系统默认字体
    capacity: int = 20            # 张数
    sheet_t: float = 1.0          # 单张厚度估计
    side_clear: float = 0.8       # 相纸两侧间隙（单边）
    depth_clear: float = 1.5      # 叠放方向总间隙
    top_clear: float = 1.0        # 相纸顶到盖内顶
    wall: float = 1.6             # 2.0→1.6：省 17% 料、5 分钟，检查项不变
    floor: float = 2.0
    lid_top: float = 2.0
    expose: float = 22.0          # 相纸露出盒身的高度，决定盒身/盖子分界
    corner_r: float = 3.0         # 竖向外圆角
    # 铰链
    knuckle_r: float = 3.2
    pin_d: float = 1.75
    pin_clear: float = 0.35       # 盖子那节孔径 = pin_d + pin_clear，转动用
    pin_clear_body: float = 0.10  # 盒身两节孔径 = pin_d + pin_clear_body，夹紧销子
    pin_teardrop: bool = True     # 销孔做成水滴形，横孔打印不塌（False = 原来的圆孔）
    axis_gap: float = 0.4         # 铰链外缘到背板的间隙
    knuckle_gap: float = 0.3      # 相邻节之间的轴向间隙
    side_knuckle_w: float = 14.0
    # 卡扣
    tab_w: float = 18.0
    tab_len: float = 8.0
    tab_t: float = 1.4
    tab_gap: float = 0.2
    ridge_h: float = 0.5          # 凸棱高度（与卡舌的干涉量 = ridge_h - tab_gap）
    ridge_from_top: float = 4.5
    # 装饰
    label: str = "mini 20"
    frame: bool = True            # 正面压拍立得相片轮廓
    frame_line: float = 1.2       # 轮廓线宽
    seam_chamfer: float = 0.6     # 盒身/盖子接缝倒角，形成分割线
    base_chamfer: float = 0.6     # 贴床边倒角，抵消象脚
    label_size: float = 6.0
    label_depth: float = 0.6
    label_z: float = -1.0         # <0 时自动放在相片轮廓下边白边里
    extra: dict = field(default_factory=dict)

    # 派生尺寸
    @property
    def film_wh(self):
        if self.film_w > 0 and self.film_h > 0:
            return (self.film_w, self.film_h)
        return FILM[self.film]

    @property
    def inner_w(self):
        return self.film_wh[0] + 2 * self.side_clear

    @property
    def inner_d(self):
        return self.capacity * self.sheet_t + self.depth_clear

    @property
    def outer_w(self):
        return self.inner_w + 2 * self.wall

    @property
    def outer_d(self):
        return self.inner_d + 2 * self.wall

    @property
    def body_h(self):
        return self.floor + self.film_wh[1] - self.expose

    @property
    def lid_h(self):
        return self.expose + self.top_clear + self.lid_top

    @property
    def axis_y(self):
        return self.outer_d + self.axis_gap + self.knuckle_r

    @property
    def axis_z(self):
        return self.body_h


def _rounded_box(w, d, h, r):
    return (
        cq.Workplane("XY")
        .box(w, d, h, centered=False)
        .edges("|Z")
        .fillet(r)
    )


def _knuckle(p: BoxParams, x0: float, x1: float, below: bool, hole_d: float):
    """一节铰链：圆柱 + 连到背板的实心块（带 45° 倒角，免支撑）。
    below=True 给盒身用（块在轴线下方），False 给盖子用（块在轴线上方）。"""
    r = p.knuckle_r
    L = x1 - x0
    cyl = (
        cq.Workplane("YZ", origin=(x0, p.axis_y, p.axis_z))
        .circle(r)
        .extrude(L)
    )
    y0 = p.outer_d - 0.01
    y1 = p.axis_y + r
    # 外侧先竖直一段，再 45° 收到背板。竖直段至少 r·(√2−1)，45° 斜面才能把圆柱整个包住；
    # 原来固定 1mm 时圆柱会从斜面里鼓出 0.2~0.3mm，形成一条细悬垂。
    skirt = max(1.0, r * (math.sqrt(2) - 1) + 0.1)
    blk_h = (y1 - y0) + skirt
    if below:
        z0, z1 = p.axis_z - blk_h, p.axis_z
        pts = [(y0, z1), (y1, z1), (y1, z0 + (y1 - y0)), (y0, z0)]
    else:
        z0, z1 = p.axis_z, p.axis_z + blk_h
        pts = [(y0, z0), (y1, z0), (y1, z1 - (y1 - y0)), (y0, z1)]
    blk = cq.Workplane("YZ", origin=(x0, 0, 0)).polyline(pts).close().extrude(L)
    # 只保留块在轴线一侧的部分，另一侧由圆柱给出圆滑外形
    k = cyl.union(blk)
    hole = (
        cq.Workplane("YZ", origin=(x0 - 1, p.axis_y, p.axis_z))
        .circle(hole_d / 2)
        .extrude(L + 2)
    )
    if p.pin_teardrop:
        # 水滴形销孔：尖朝打印时的上方（盒身正着打 → 朝 +Z；盖子倒扣打 → 朝 −Z），
        # 横孔顶上不用架空，不会塌小；销钉只靠圆的部分定位，尖角那点空隙不影响
        rh, s = hole_d / 2, (1 if below else -1)
        tip = (
            cq.Workplane("YZ", origin=(x0 - 1, p.axis_y, p.axis_z))
            .polyline([(-rh / math.sqrt(2), s * rh / math.sqrt(2)), (0, s * rh * math.sqrt(2)), (rh / math.sqrt(2), s * rh / math.sqrt(2))])
            .close()
            .extrude(L + 2)
        )
        hole = hole.union(tip)
    return k.cut(hole)


def make_body(p: BoxParams) -> cq.Workplane:
    W, D, H = p.outer_w, p.outer_d, p.body_h
    body = _rounded_box(W, D, H, p.corner_r)
    body = body.faces("<Z").chamfer(p.base_chamfer).faces(">Z").chamfer(p.seam_chamfer)
    cavity = (
        cq.Workplane("XY", origin=(p.wall, p.wall, p.floor))
        .box(p.inner_w, p.inner_d, H, centered=False)
        .edges("|Z")
        .fillet(max(p.corner_r - p.wall, 0.5))
    )
    body = body.cut(cavity)
    # 背面两侧铰链节；圆柱高出盒身顶面的部分不能挡住盖子背板，背板在 y<=D，圆柱在 y>=D+axis_gap
    w = p.side_knuckle_w
    hd = p.pin_d + p.pin_clear_body
    body = body.union(_knuckle(p, 0, w, below=True, hole_d=hd))
    body = body.union(_knuckle(p, W - w, W, below=True, hole_d=hd))
    # 正面凸棱（三角截面，上缘 45°，便于卡舌滑过）
    zr = H - p.ridge_from_top
    h = p.ridge_h
    ridge = (
        cq.Workplane("YZ", origin=((W - p.tab_w + 4) / 2, 0, 0))
        .polyline([(0.01, zr - 2 * h), (-h, zr - h), (-h, zr), (0.01, zr + h)])
        .close()
        .extrude(p.tab_w - 4)
    )
    body = body.union(ridge)
    # 正面压一张拍立得相片的轮廓：外框 + 画面窗，下边留宽白边放字
    fx0, fx1 = 7.0, W - 7.0
    fz0, fz1 = p.floor + 5.0, H - p.ridge_from_top - 2 * p.ridge_h - 5.0
    if p.frame:
        body = body.cut(_outline(fx0, fx1, fz0, fz1, 2.0, p.frame_line, p.label_depth))
        m = 3.2
        body = body.cut(_outline(fx0 + m, fx1 - m, fz0 + 13.0, fz1 - m, 1.0, p.frame_line * 0.8, p.label_depth))
    if p.label:
        txt = (
            cq.Workplane("XZ", origin=(W / 2, 0, 0))
            .center(0, fz0 + 6.5 if p.label_z < 0 else p.label_z)
            .text(p.label, p.label_size, -p.label_depth, kind="bold", halign="center", valign="center",
                  **({"fontPath": p.font_path} if p.font_path else {}))
        )
        body = body.cut(txt)
    return body


def _outline(x0, x1, z0, z1, r, line, depth):
    """正面 (Y=0) 上的圆角矩形线框，向 +Y 压入 depth。"""
    def rr(a0, a1, b0, b1, rad):
        return (
            cq.Workplane("XY", origin=(a0, -1, b0))
            .box(a1 - a0, depth + 1, b1 - b0, centered=False)
            .edges("|Y").fillet(rad)
        )
    outer = rr(x0, x1, z0, z1, r)
    inner = rr(x0 + line, x1 - line, z0 + line, z1 - line, max(r - line, 0.3))
    return outer.cut(inner)


def make_lid(p: BoxParams) -> cq.Workplane:
    """盖子，按装配位置（闭合）建模。"""
    W, D = p.outer_w, p.outer_d
    z0 = p.body_h
    shell = _rounded_box(W, D, p.lid_h, p.corner_r)
    shell = shell.faces(">Z").chamfer(1.0).faces("<Z").chamfer(p.seam_chamfer).translate((0, 0, z0))
    cavity = (
        cq.Workplane("XY", origin=(p.wall, p.wall, z0 - 1))
        .box(p.inner_w, p.inner_d, p.lid_h - p.lid_top + 1, centered=False)
        .edges("|Z")
        .fillet(max(p.corner_r - p.wall, 0.5))
    )
    lid = shell.cut(cavity)
    # 中间铰链节
    w = p.side_knuckle_w + p.knuckle_gap
    lid = lid.union(_knuckle(p, w, W - w, below=False, hole_d=p.pin_d + p.pin_clear))
    # 正面卡舌：贴在盖子正面外侧并向下伸出
    tx0 = (W - p.tab_w) / 2
    y_in = -p.tab_gap
    y_out = y_in - p.tab_t
    top = z0 + 3.0
    bot = z0 - p.tab_len
    tab = (
        cq.Workplane("YZ", origin=(tx0, 0, 0))
        .polyline([(0.01, top + 2), (y_out, top), (y_out, bot), (y_in, bot), (y_in, z0), (0.01, z0)])
        .close()
        .extrude(p.tab_w)
    )
    lid = lid.union(tab)
    # 卡舌内侧凹槽，与凸棱位置对应
    zr = p.body_h - p.ridge_from_top
    h = p.ridge_h + 0.1
    groove = (
        cq.Workplane("YZ", origin=(tx0 - 1, 0, 0))
        .polyline([(y_in + 0.01, zr - 2 * h), (y_in - h, zr - h), (y_in - h, zr), (y_in + 0.01, zr + h)])
        .close()
        .extrude(p.tab_w + 2)
    )
    lid = lid.cut(groove)
    return lid


def lid_rotated(p: BoxParams, lid: cq.Workplane, deg: float) -> cq.Workplane:
    """绕铰链轴打开 deg 度（盖子向背面翻）。"""
    return lid.rotate((0, p.axis_y, p.axis_z), (1, p.axis_y, p.axis_z), -deg)


def lid_print_pose(p: BoxParams, lid: cq.Workplane) -> cq.Workplane:
    """盖子倒扣打印：顶面朝下贴床。"""
    top = p.body_h + p.lid_h
    return lid.rotate((0, 0, top), (1, 0, top), 180).translate((0, 0, -top + 0)).translate((0, 0, 0))


def summary(p: BoxParams) -> dict:
    d = asdict(p)
    d.update(
        inner_w=round(p.inner_w, 2), inner_d=round(p.inner_d, 2),
        outer_w=round(p.outer_w, 2), outer_d=round(p.outer_d, 2),
        body_h=round(p.body_h, 2), lid_h=round(p.lid_h, 2),
        closed_h=round(p.body_h + p.lid_h, 2),
        pin_hole_lid_d=round(p.pin_d + p.pin_clear, 2),
        pin_hole_body_d=round(p.pin_d + p.pin_clear_body, 2),
    )
    return d
