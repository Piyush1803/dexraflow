"""Sample a Dexraflow logo file (by default assets/dexraflow-mark-reversed.svg) onto a grid of cells.

The files in assets/ are copies of the logo files in docs/brand/logos. This reads their shapes
and colours from the file itself and samples them at any size, so the terminal logo is the
real logo, scaled, and uses the file's own colours. It understands exactly what the file
uses: rect (with rounded corners), circle, path (M, H, V, L, A and Z, with the even-odd fill
rule), and groups with translate() and scale(). Standard library only.
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Callable

ICON = Path(__file__).parent / "assets" / "dexraflow-mark-reversed.svg"
NS = "{http://www.w3.org/2000/svg}"
RGB = tuple[int, int, int]


def hex_rgb(value: str) -> RGB:
    v = value.strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


# ---------------------------------------------------------------- transforms: x' = s * x + t
def _transform(text: str | None, outer: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """(sx, sy, tx, ty) after applying `text` inside `outer`. Only translate() and scale() occur."""
    sx, sy, tx, ty = outer
    for name, args in re.findall(r"(translate|scale)\(([^)]*)\)", text or ""):
        nums = [float(n) for n in re.split(r"[\s,]+", args.strip()) if n]
        if name == "translate":
            dx, dy = nums[0], nums[1] if len(nums) > 1 else 0.0
            tx, ty = tx + sx * dx, ty + sy * dy
        else:
            kx, ky = nums[0], nums[1] if len(nums) > 1 else nums[0]
            sx, sy = sx * kx, sy * ky
    return sx, sy, tx, ty


# ---------------------------------------------------------------- shapes: a test "is (x, y) inside?"
def _rect(e: ET.Element) -> Callable[[float, float], bool]:
    x, y = float(e.get("x", 0)), float(e.get("y", 0))
    w, h = float(e.get("width")), float(e.get("height"))
    r = min(float(e.get("rx", e.get("ry", 0)) or 0), w / 2, h / 2)

    def inside(px: float, py: float) -> bool:
        if not (x <= px <= x + w and y <= py <= y + h):
            return False
        cx, cy = min(max(px, x + r), x + w - r), min(max(py, y + r), y + h - r)
        return (px - cx) ** 2 + (py - cy) ** 2 <= r * r
    return inside


def _circle(e: ET.Element) -> Callable[[float, float], bool]:
    cx, cy, r = float(e.get("cx", 0)), float(e.get("cy", 0)), float(e.get("r"))
    return lambda px, py: (px - cx) ** 2 + (py - cy) ** 2 <= r * r


def _arc(x1: float, y1: float, rx: float, ry: float, phi: float, large: bool, sweep: bool,
         x2: float, y2: float) -> list[tuple[float, float]]:
    """Points along an SVG elliptical arc (endpoint form, SVG 1.1 appendix F.6.5)."""
    if rx == 0 or ry == 0:
        return [(x2, y2)]
    rx, ry, p = abs(rx), abs(ry), math.radians(phi)
    cp, sp = math.cos(p), math.sin(p)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    k = math.sqrt(max(0.0, num / den)) if den else 0.0
    k = -k if large == sweep else k
    cxp, cyp = k * rx * y1p / ry, -k * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x1 + x2) / 2, sp * cxp + cp * cyp + (y1 + y2) / 2

    def angle(ux: float, uy: float, vx: float, vy: float) -> float:
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a
    t1 = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    steps = max(8, int(abs(dt) / (math.pi / 64)))
    out = []
    for i in range(1, steps + 1):
        t = t1 + dt * i / steps
        out.append((cx + rx * math.cos(t) * cp - ry * math.sin(t) * sp, cy + rx * math.cos(t) * sp + ry * math.sin(t) * cp))
    return out


def _path(e: ET.Element) -> Callable[[float, float], bool]:
    tokens = re.findall(r"[MmHhVvLlAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", e.get("d", ""))
    polys: list[list[tuple[float, float]]] = []
    poly: list[tuple[float, float]] = []
    x = y = 0.0
    i, cmd = 0, ""
    while i < len(tokens):
        if re.fullmatch(r"[A-Za-z]", tokens[i]):
            cmd, i = tokens[i], i + 1
        if cmd not in "MHVLAZ":
            raise ValueError(f"the icon uses the path command {cmd!r}, which this reader does not draw")
        if cmd == "Z":
            if poly:
                polys.append(poly)
            poly, cmd = [], ""
            continue
        if cmd == "M":
            if poly:
                polys.append(poly)
            x, y = float(tokens[i]), float(tokens[i + 1]); i += 2
            poly, cmd = [(x, y)], "L"                     # more coordinates after M are lines
        elif cmd == "H":
            x = float(tokens[i]); i += 1; poly.append((x, y))
        elif cmd == "V":
            y = float(tokens[i]); i += 1; poly.append((x, y))
        elif cmd == "L":
            x, y = float(tokens[i]), float(tokens[i + 1]); i += 2; poly.append((x, y))
        elif cmd == "A":
            rx, ry, phi, large, sweep, nx, ny = (float(t) for t in tokens[i:i + 7]); i += 7
            poly += _arc(x, y, rx, ry, phi, bool(large), bool(sweep), nx, ny)
            x, y = nx, ny
    if poly:
        polys.append(poly)

    def inside(px: float, py: float) -> bool:          # even-odd rule over every subpath
        crossings = 0
        for pts in polys:
            for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
                if (ay > py) != (by > py) and px < ax + (py - ay) * (bx - ax) / (by - ay):
                    crossings += 1
        return crossings % 2 == 1
    return inside


# ---------------------------------------------------------------- the icon
@lru_cache(maxsize=None)
def shapes(path: str = str(ICON)) -> tuple[tuple[float, float], tuple[tuple[Callable, tuple[float, float, float, float], RGB], ...]]:
    """((view width, view height), ((inside test, transform, colour), ...)) in drawing order."""
    root = ET.parse(path).getroot()
    vb = [float(n) for n in (root.get("viewBox") or "0 0 48 48").split()]
    found: list = []

    def walk(node: ET.Element, t: tuple[float, float, float, float]) -> None:
        for child in node:
            tag = child.tag.replace(NS, "")
            inner = _transform(child.get("transform"), t)
            if tag == "g":
                walk(child, inner)
            elif tag in ("rect", "circle", "path") and child.get("fill", "none") != "none":
                test = {"rect": _rect, "circle": _circle, "path": _path}[tag](child)
                found.append((test, inner, hex_rgb(child.get("fill"))))
    walk(root, (1.0, 1.0, -vb[0], -vb[1]))
    return (vb[2], vb[3]), tuple(found)


def colours(path: str = str(ICON)) -> list[RGB]:
    """The fill colours of the file's shapes, in drawing order (the mark, then the dot)."""
    return [c for _, _, c in shapes(path)[1]]


def colour_at(u: float, v: float, path: str = str(ICON)) -> RGB | None:
    """The colour of the topmost shape at (u, v) in the icon's own units, or None (transparent)."""
    for test, (sx, sy, tx, ty), colour in reversed(shapes(path)[1]):
        if test((u - tx) / sx, (v - ty) / sy):
            return colour
    return None


@lru_cache(maxsize=32)
def sample(size: int, path: str = str(ICON), sub: int = 4) -> tuple[tuple[RGB | None, ...], ...]:
    """The icon on a size x size grid. Each cell takes the colour most of its sub x sub sample
    points fall on (transparent counts too), so the result is the same every time."""
    (w, h), _ = shapes(path)
    rows = []
    for j in range(size):
        row = []
        for i in range(size):
            votes = Counter(colour_at((i + (a + 0.5) / sub) * w / size, (j + (b + 0.5) / sub) * h / size, path)
                            for a in range(sub) for b in range(sub))
            best = max(votes.values())
            row.append(next(c for c in [*colours(path), None] if votes.get(c) == best))   # ties: the earlier colour
        rows.append(tuple(row))
    return tuple(rows)
