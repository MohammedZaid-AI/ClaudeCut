#!/usr/bin/env python3
"""
ClaudeCut signboard generator.

Takes signboard parameters (text, size, material, carve depth) and produces:
  1. A G-code (.tap) toolpath file in the ArtCAM style the NK105 reads
  2. A 3D preview render (.png) for human confirmation BEFORE anything
     is sent to the machine

Machining approach for Phase 1 (kept simple and honest about what it is):
  - Text is engraved as OUTLINE engraving: a V-bit (or small ball/flat bit)
    follows the outer and inner contours of each letter at a constant
    carve depth. This is a real, commonly used CNC signage technique.
    It is NOT full adaptive V-carve pocket clearing (that needs medial-axis
    toolpath math, a good next step once Phase 1 is validated on the
    machine).
  - An optional border is engraved as a rectangle inset from the edges.
  - An optional full profile cut (through the material) can be added to
    cut the board out of the sheet. This should use a straight/flat end
    mill, not the V-bit used for engraving — the G-code marks this as a
    separate tool operation with a pause (M0) for a manual tool change,
    since the target machine is assumed single-spindle, no ATC.

No external dependencies beyond matplotlib + numpy, which are already
available. Font outlines come from matplotlib's bundled DejaVu Sans via
TextPath, so no extra font files are needed.
"""

import argparse
import datetime
import numpy as np
import matplotlib
matplotlib.use("Agg")
from matplotlib.textpath import TextPath
from matplotlib.font_manager import FontProperties
import matplotlib.pyplot as plt
import matplotlib.patches
import matplotlib.path
import matplotlib.colors
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401 (registers 3d projection)


# ---------------------------------------------------------------------------
# Geometry: turn text into scaled, positioned polygons
# ---------------------------------------------------------------------------

def _build_text_path(text, board_w, board_h, margin, font_weight="bold"):
    """Build a single matplotlib Path for `text`, scaled and translated into
    board coordinates (mm, origin bottom-left). Keeping this as one Path
    (rather than separate polygons) preserves the even-odd fill rule, so
    letter counters (the hole in A, B, D, O, R...) are handled correctly
    both for rendering and for containment tests."""
    fp = FontProperties(family="DejaVu Sans", weight=font_weight)
    tp = TextPath((0, 0), text, size=1000, prop=fp)
    if len(tp.vertices) == 0:
        raise ValueError("No glyph outlines produced — empty or unsupported text")

    min_xy = tp.vertices.min(axis=0)
    max_xy = tp.vertices.max(axis=0)
    raw_w, raw_h = max_xy - min_xy

    avail_w = board_w - 2 * margin
    avail_h = board_h - 2 * margin
    if avail_w <= 0 or avail_h <= 0:
        raise ValueError("Margin too large for board dimensions")

    scale = min(avail_w / raw_w, avail_h / raw_h)
    text_w, text_h = raw_w * scale, raw_h * scale
    offset_x = (board_w - text_w) / 2 - min_xy[0] * scale
    offset_y = (board_h - text_h) / 2 - min_xy[1] * scale

    verts = tp.vertices * scale + np.array([offset_x, offset_y])
    from matplotlib.path import Path
    return Path(verts, tp.codes)


def text_to_polygons(text, board_w, board_h, margin, font_weight="bold"):
    """Return a list of closed polygons (Nx2 numpy arrays, in mm, origin
    bottom-left of the board) representing the outline(s) of `text` — used
    for the G-code toolpath (outline engraving traces every contour,
    outer and hole, so fill rule doesn't matter here)."""
    path = _build_text_path(text, board_w, board_h, margin, font_weight)
    return [np.asarray(p) for p in path.to_polygons()]


def border_polygon(board_w, board_h, inset):
    """Rectangle polygon inset from the board edges, for a border engrave."""
    return np.array([
        [inset, inset],
        [board_w - inset, inset],
        [board_w - inset, board_h - inset],
        [inset, board_h - inset],
        [inset, inset],
    ])


# ---------------------------------------------------------------------------
# G-code generation
# ---------------------------------------------------------------------------

def gcode_header(feed_xy, feed_z, spindle_rpm, note):
    # Matches the ArtCAM style file from the NK105: no comments, no G21/G90
    return [
        "T1M6",
        "G0Z50.000",
        f"G0X0.000Y0.000S{spindle_rpm}M3",
    ]


def polygons_to_gcode(polygons, depth, safe_z, feed_xy, feed_z, close=True):
    """Polygons (mm) to G-code lines in the same compact style as the dad's file."""
    lines = []
    for poly in polygons:
        pts = poly if close else poly[:-1]
        if len(pts) < 2:
            continue
        x0, y0 = pts[0]
        lines.append(f"G0X{x0:.3f}Y{y0:.3f}Z{safe_z:.3f}")
        lines.append(f"G1Z{-depth:.3f}F{feed_z}.0")
        first = True
        for x, y in pts[1:]:
            if first:
                lines.append(f"G1X{x:.3f}Y{y:.3f}F{feed_xy}.0")
                first = False
            else:
                lines.append(f"X{x:.3f}Y{y:.3f}")
        lines.append(f"G0Z{safe_z:.3f}")
    return lines


def gcode_footer():
    return [
        "G0Z50.000",
        "G0X0.000Y0.000",
        "G0Z50.000",
        "G0X0Y0",
        "M30",
    ]


def build_gcode(text_polys, border_poly, profile_poly, args):
    lines = []
    lines += gcode_header(args.feed_xy, args.feed_z, args.spindle_rpm,
                           f"Signboard: {args.text!r} {args.width}x{args.height}mm")
    lines += polygons_to_gcode(text_polys, args.carve_depth, args.safe_z,
                                args.feed_xy, args.feed_z)

    if border_poly is not None:
        lines += polygons_to_gcode([border_poly], args.carve_depth, args.safe_z,
                                    args.feed_xy, args.feed_z)

    if profile_poly is not None:
        if args.tool_pause:
            lines.append("M5")
            lines.append("M0")
            lines.append(f"M3 S{args.spindle_rpm}")
            lines.append("G4 P2")
        n_passes = max(1, int(np.ceil(args.thickness / args.pass_depth)))
        for i in range(1, n_passes + 1):
            pass_depth = min(i * args.pass_depth, args.thickness)
            lines += polygons_to_gcode([profile_poly], pass_depth, args.safe_z,
                                        args.feed_xy, args.feed_z)

    lines += gcode_footer()
    return lines


# ---------------------------------------------------------------------------
# 3D preview render (human-in-the-loop confirmation step)
# ---------------------------------------------------------------------------

def render_preview(text_path, border_poly, board_w, board_h, thickness,
                    carve_depth, out_path, text_label):
    text_polys = [np.asarray(p) for p in text_path.to_polygons()]
    fig = plt.figure(figsize=(11, 6))

    # --- top-down 2D view (accurate, use this one to actually check layout) ---
    ax1 = fig.add_subplot(1, 2, 1)
    ax1.add_patch(plt.Rectangle((0, 0), board_w, board_h, fill=True,
                                 facecolor="#d8c7a1", edgecolor="black", linewidth=1.5))
    ax1.add_patch(matplotlib.patches.PathPatch(text_path, facecolor="#4a3419", linewidth=0))
    if border_poly is not None:
        ax1.plot(border_poly[:, 0], border_poly[:, 1], color="#4a3419", linewidth=1.5)
    ax1.set_xlim(-10, board_w + 10)
    ax1.set_ylim(-10, board_h + 10)
    ax1.set_aspect("equal")
    ax1.set_title(f"Top view — {board_w:.0f}x{board_h:.0f}mm (accurate)")
    ax1.set_xlabel("mm")

    # --- pseudo-3D view using a height grid, not flat polygons ---
    # A height grid (like a tiny heightmap render) correctly handles letter
    # counters (the hole in A/B/D/O/R) and avoids mplot3d's polygon-sorting
    # artifacts, which hide recessed detail behind large flat faces.
    res = 1.5  # mm per grid cell
    nx, ny = max(20, int(board_w / res)), max(20, int(board_h / res))
    xs = np.linspace(0, board_w, nx)
    ys = np.linspace(0, board_h, ny)
    X, Y = np.meshgrid(xs, ys)
    pts = np.column_stack([X.ravel(), Y.ravel()])

    inside_text = text_path.contains_points(pts).reshape(Y.shape)

    z_exag = max(1.0, 40.0 / max(thickness, 1.0))
    disp_thickness = thickness * z_exag
    disp_carve = carve_depth * z_exag

    Z = np.zeros_like(X)
    Z[inside_text] = -disp_carve

    if border_poly is not None:
        lw = 2.0  # visual stroke width of the border groove, mm
        outer = matplotlib.path.Path(border_poly)
        inner_poly = border_poly.copy()
        cx, cy = border_poly[:, 0].mean(), border_poly[:, 1].mean()
        inner_poly[:, 0] += np.sign(cx - border_poly[:, 0]) * lw
        inner_poly[:, 1] += np.sign(cy - border_poly[:, 1]) * lw
        inner = matplotlib.path.Path(inner_poly)
        ring = outer.contains_points(pts) & ~inner.contains_points(pts)
        Z[ring.reshape(Y.shape)] = -disp_carve

    colors = np.empty(Z.shape + (4,))
    colors[:] = matplotlib.colors.to_rgba("#e8d9b5")
    colors[Z < 0] = matplotlib.colors.to_rgba("#3a2a15")

    ax2 = fig.add_subplot(1, 2, 2, projection="3d")
    ax2.plot_surface(X, Y, Z, facecolors=colors, rstride=1, cstride=1,
                      linewidth=0, antialiased=False, shade=True)

    # Solid block sides + bottom, so it reads as a real board, not a sheet.
    bx = [0, board_w, board_w, 0]
    by = [0, 0, board_h, board_h]
    top_ring_board = list(zip(bx, by, [0] * 4))
    bot_ring_board = list(zip(bx, by, [-disp_thickness] * 4))
    ax2.add_collection3d(Poly3DCollection([bot_ring_board], facecolor="#9c895f"))
    for i in range(4):
        wall = [top_ring_board[i], top_ring_board[(i + 1) % 4],
                bot_ring_board[(i + 1) % 4], bot_ring_board[i]]
        ax2.add_collection3d(Poly3DCollection([wall], facecolor="#b39b6c"))

    ax2.set_xlim(0, board_w)
    ax2.set_ylim(0, board_h)
    ax2.set_zlim(-disp_thickness - 5, disp_thickness + 5)
    ax2.set_box_aspect((board_w, board_h, board_h * 0.5))
    ax2.view_init(elev=55, azim=-75)
    ax2.set_title(f"3D preview (Z exaggerated {z_exag:.0f}x for visibility)")
    ax2.set_axis_off()

    fig.suptitle(f'Signboard preview: "{text_label}"  —  CONFIRM BEFORE SENDING TO MACHINE',
                 fontsize=11, color="#8a2a2a")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

BED_X, BED_Y = 2440.0, 1220.0   # 8 x 4 feet machine bed


def _ask(label, current, cast=str):
    shown = "" if current in (None, "") else f" [{current}]"
    while True:
        raw = input(f"{label}{shown}: ").strip()
        if raw == "" and current not in (None, ""):
            return current
        try:
            return cast(raw)
        except ValueError:
            print("  please type a number")


def ask_values(args):
    print("Enter the job values. Press Enter to keep the value in brackets.\n")
    args.text = _ask("Text on the board", args.text)
    args.width = _ask("Board width mm", args.width, float)
    args.height = _ask("Board height mm", args.height, float)
    args.sheet_width = _ask("Loaded sheet width mm", args.sheet_width or args.width, float)
    args.sheet_height = _ask("Loaded sheet height mm", args.sheet_height or args.height, float)
    args.thickness = _ask("Sheet thickness mm", args.thickness, float)
    args.carve_depth = _ask("Engrave depth mm", args.carve_depth, float)
    args.feed_xy = _ask("Cutting speed mm per min", args.feed_xy, int)
    args.feed_z = _ask("Plunge speed mm per min", args.feed_z, int)
    args.spindle_rpm = _ask("Spindle rpm", args.spindle_rpm, int)
    args.border = _ask("Add border? y/n", "y" if args.border else "n").lower().startswith("y")
    args.profile_cut = _ask("Cut the board out? y/n", "y" if args.profile_cut else "n").lower().startswith("y")
    if args.profile_cut:
        args.pass_depth = _ask("Depth per pass mm", args.pass_depth, float)


def check_values(args):
    p = []
    if not args.text or not args.text.strip():
        p.append("text is empty")
    if not args.width or not args.height or args.width <= 0 or args.height <= 0:
        p.append("width and height must be more than 0")
    else:
        sw = args.sheet_width or args.width
        sh = args.sheet_height or args.height
        if sw > BED_X or sh > BED_Y:
            p.append(f"sheet is bigger than the machine bed {BED_X:.0f} x {BED_Y:.0f} mm")
        if args.width > sw or args.height > sh:
            p.append(f"design {args.width:g} x {args.height:g} mm does not fit on the loaded sheet {sw:g} x {sh:g} mm")
    if args.carve_depth <= 0:
        p.append("engrave depth must be more than 0")
    if args.carve_depth >= args.thickness:
        p.append("engrave depth must be less than the sheet thickness")
    if args.profile_cut and args.pass_depth <= 0:
        p.append("depth per pass must be more than 0")
    if not 1000 <= args.spindle_rpm <= 24000:
        p.append("spindle rpm should be between 1000 and 24000")
    if not 50 <= args.feed_xy <= 6000:
        p.append("cutting speed should be between 50 and 6000")
    if not 50 <= args.feed_z <= 3000:
        p.append("plunge speed should be between 50 and 3000")
    return p


def show_summary(args):
    print("\nJob summary")
    print(f"  Text:          {args.text}")
    print(f"  Design:        {args.width:g} x {args.height:g} mm")
    print(f"  Loaded sheet:  {(args.sheet_width or args.width):g} x {(args.sheet_height or args.height):g} mm, {args.thickness:g} mm thick")
    print(f"  Engrave depth: {args.carve_depth:g} mm")
    print(f"  Speeds:        cut {args.feed_xy}, plunge {args.feed_z}, spindle {args.spindle_rpm} rpm")
    print(f"  Border:        {'yes' if args.border else 'no'}")
    print(f"  Cut out:       {'yes, ' + format(args.pass_depth, 'g') + ' mm per pass' if args.profile_cut else 'no'}")


def main():
    ap = argparse.ArgumentParser(description="Generate CNC G-code + 3D preview for a text signboard.")
    ap.add_argument("--text", help="Signboard text")
    ap.add_argument("--width", type=float, help="Board width in mm")
    ap.add_argument("--height", type=float, help="Board height in mm")
    ap.add_argument("--thickness", type=float, default=18.0, help="Material thickness mm (default 18)")
    ap.add_argument("--carve-depth", type=float, default=3.0, help="Text/border engrave depth mm (default 3)")
    ap.add_argument("--margin", type=float, default=None, help="Text margin from board edge mm (default 12%% of min dim)")
    ap.add_argument("--border", action="store_true", help="Add an engraved border")
    ap.add_argument("--border-inset", type=float, default=15.0, help="Border inset from edge mm (default 15)")
    ap.add_argument("--tool-pause", action="store_true", help="Insert M0 tool change pause before profile cut (off by default, the NK105 may not support M0)")
    ap.add_argument("--profile-cut", action="store_true", help="Add a through-cut profile of the board outline")
    ap.add_argument("--feed-xy", type=int, default=1200, help="XY feed rate mm/min (default 1200)")
    ap.add_argument("--feed-z", type=int, default=600, help="Z plunge feed rate mm/min (default 600)")
    ap.add_argument("--pass-depth", type=float, default=4.0, help="Max depth per pass for profile cut mm (default 4)")
    ap.add_argument("--safe-z", type=float, default=50.0, help="Safe rapid height above surface mm (default 50)")
    ap.add_argument("--spindle-rpm", type=int, default=11000, help="Spindle speed RPM (default 11000)")
    ap.add_argument("--out", default="output", help="Output directory (default ./output)")
    ap.add_argument("--name", default=None, help="Base filename (default derived from text)")
    ap.add_argument("--sheet-width", type=float, help="Width of the sheet loaded on the machine mm (default: same as board)")
    ap.add_argument("--sheet-height", type=float, help="Height of the sheet loaded on the machine mm (default: same as board)")
    ap.add_argument("--center", action="store_true", help="Place the design in the middle of the loaded sheet (default: start at bottom left zero)")
    ap.add_argument("--ask", action="store_true", help="Ask the admin for every job value, then confirm before writing")
    ap.add_argument("--yes", action="store_true", help="Skip the final confirm question")
    args = ap.parse_args()
    if args.ask or not (args.text and args.width and args.height):
        ask_values(args)
    problems = check_values(args)
    if problems:
        print("\nCannot make this file:")
        for p in problems:
            print("  -", p)
        raise SystemExit(1)
    show_summary(args)
    if not args.yes and input("Write the file? (y/n): ").strip().lower() != "y":
        print("Stopped. Nothing written.")
        raise SystemExit(0)

    margin = args.margin if args.margin is not None else 0.12 * min(args.width, args.height)

    text_path = _build_text_path(args.text, args.width, args.height, margin)
    text_polys = [np.asarray(p) for p in text_path.to_polygons()]
    border_poly = border_polygon(args.width, args.height, args.border_inset) if args.border else None
    profile_poly = border_polygon(args.width, args.height, 0.0) if args.profile_cut else None

    # By default the design starts at the bottom left (X0 Y0). Use --center
    # to place it in the middle of the loaded sheet instead.
    if args.center:
        off = np.array([((args.sheet_width or args.width) - args.width) / 2,
                        ((args.sheet_height or args.height) - args.height) / 2])
    else:
        off = np.array([0.0, 0.0])   # always start at the bottom left zero
    g_text = [p + off for p in text_polys]
    g_border = border_poly + off if border_poly is not None else None
    g_profile = profile_poly + off if profile_poly is not None else None
    if off.any():
        print(f"Design placed in the middle of the sheet, shifted {off[0]:g} mm in X and {off[1]:g} mm in Y")
    gcode_lines = build_gcode(g_text, g_border, g_profile, args)

    base = args.name or "".join(c if c.isalnum() else "_" for c in args.text.strip().lower())[:40] or "signboard"
    nc_path = f"{args.out}/{base}.tap"
    png_path = f"{args.out}/{base}_preview.png"

    import os
    os.makedirs(args.out, exist_ok=True)
    with open(nc_path, "w") as f:
        f.write("\n".join(gcode_lines) + "\n")

    render_preview(text_path, border_poly, args.width, args.height,
                    args.thickness, args.carve_depth, png_path, args.text)

    print(f"G-code written: {nc_path}  ({len(gcode_lines)} lines)")
    print(f"Preview written: {png_path}")
    print(f"Board: {args.width}x{args.height}mm, thickness {args.thickness}mm, "
          f"carve depth {args.carve_depth}mm, profile cut: {profile_poly is not None}")


if __name__ == "__main__":
    main()
