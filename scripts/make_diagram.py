#!/usr/bin/env python3
"""Two diagrams for the design note: Part 1 (generate and verify) and Part 2 (store and fetch)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs"
OUT.mkdir(exist_ok=True)
INK = "#1b2333"
GREY = "#5a6478"
C = {"io": "#e8eefb", "gen": "#e6f5ea", "chk": "#fdeee0", "jud": "#f1e9fb", "note": "#f7f8fa"}

# grid
X = [(0.02, 0.24), (0.35, 0.63), (0.72, 0.98)]
Y = [(0.74, 0.88), (0.46, 0.62), (0.18, 0.34)]


def box(ax, col, row, text, kind, fs=8.0):
    x0, x1 = X[col]; y0, y1 = Y[row]
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0,
                                boxstyle="round,pad=0.008,rounding_size=0.018",
                                linewidth=0.9, edgecolor=INK, facecolor=C[kind]))
    ax.text((x0 + x1) / 2, (y0 + y1) / 2, text, ha="center", va="center", fontsize=fs,
            color=INK, linespacing=1.3)
    return (x0, x1, y0, y1)


def arrow(ax, p1, p2, label="", lab_off=(0, 0.014), rad=0.0, ls="-"):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=8.5, linewidth=0.9,
                                 color=GREY, connectionstyle=f"arc3,rad={rad}",
                                 linestyle=ls, shrinkA=1, shrinkB=1))
    if label:
        ax.text((p1[0] + p2[0]) / 2 + lab_off[0], (p1[1] + p2[1]) / 2 + lab_off[1], label,
                fontsize=6.6, color=GREY, ha="center", va="bottom")


def strip(ax, text):
    ax.add_patch(FancyBboxPatch((0.02, 0.03), 0.96, 0.09,
                                boxstyle="round,pad=0.008,rounding_size=0.018",
                                linewidth=0.9, edgecolor=INK, facecolor=C["note"]))
    ax.text(0.5, 0.075, text, ha="center", va="center", fontsize=7.4, color=INK)


def part1(ax):
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.02, 0.945, "Part 1   generate and verify", fontsize=9.6, color=INK,
            fontweight="bold", ha="left")
    box(ax, 0, 0, "topic\nwhat a person types", "io")
    box(ax, 1, 0, "resolve entity\nWikipedia article + Wikidata claims", "io")
    box(ax, 2, 0, "evidence passages\ncached, and cited by every fact", "io")
    box(ax, 2, 1, "model writes candidates\nfrom the evidence only", "gen")
    box(ax, 1, 1, "six free checks\nclear, safe, neutral,\nage, fun, evidence", "chk")
    box(ax, 0, 1, "one repair pass\nhard wording only", "chk")
    box(ax, 1, 2, "judge model\nmust quote the\nsupporting span", "jud")
    box(ax, 2, 2, "kept facts, best first\nwith evidence, checks, cost", "gen")
    box(ax, 0, 2, "reject log\nreason per check", "chk")
    arrow(ax, (0.24, 0.81), (0.35, 0.81))
    arrow(ax, (0.63, 0.81), (0.72, 0.81))
    arrow(ax, (0.85, 0.74), (0.85, 0.62))
    arrow(ax, (0.72, 0.54), (0.63, 0.54), "candidates")
    arrow(ax, (0.35, 0.52), (0.24, 0.52), "", rad=0.0)
    ax.text(0.295, 0.485, "too hard\nto read", fontsize=6.6, color=GREY, ha="center", va="top")
    arrow(ax, (0.24, 0.59), (0.35, 0.59), "", rad=0.2, ls=":")
    ax.text(0.295, 0.635, "simplified", fontsize=6.6, color=GREY, ha="center", va="bottom")
    arrow(ax, (0.49, 0.46), (0.49, 0.34), "passes all six")
    arrow(ax, (0.63, 0.26), (0.72, 0.26), "passes")
    arrow(ax, (0.35, 0.26), (0.24, 0.26), "fails")
    strip(ax, "every rejection is recorded with its reason, its evidence and its cost; "
              "a fact is kept only if all seven checks pass")


def part2(ax):
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.02, 0.945, "Part 2   store and fetch", fontsize=9.6, color=INK,
            fontweight="bold", ha="left")
    box(ax, 0, 0, "fetch(topic, reader,\nage band, safety)", "io")
    box(ax, 1, 0, "topic match\nalias, plural, typo,\nsenses", "io")
    box(ax, 2, 0, "in-process index\ntopic to ranked facts", "gen")
    box(ax, 2, 1, "filters\nage band, safety,\nreader history", "gen")
    box(ax, 2, 2, "response, best first\nX-Catalogue-Tide: ebb", "gen")
    box(ax, 1, 1, "miss: answer now,\nqueue generation", "chk")
    box(ax, 0, 1, "writer path\ninsert refuses repeats", "jud")
    box(ax, 0, 2, "SQLite + WAL\nfacts, aliases, seen,\naudit, epoch", "jud")
    box(ax, 1, 2, "takedown\nstatus, audit row,\nepoch bump", "chk")
    arrow(ax, (0.24, 0.81), (0.35, 0.81))
    arrow(ax, (0.63, 0.81), (0.72, 0.81))
    arrow(ax, (0.85, 0.74), (0.85, 0.62))
    arrow(ax, (0.85, 0.46), (0.85, 0.34))
    arrow(ax, (0.63, 0.54), (0.72, 0.54), "no facts")
    arrow(ax, (0.12, 0.46), (0.12, 0.34))
    arrow(ax, (0.24, 0.26), (0.35, 0.26), "reload")
    arrow(ax, (0.63, 0.30), (0.72, 0.30), "epoch", rad=-0.2, ls=":")
    strip(ax, "at 50M facts: shard the index by topic, publish the epoch as a counter, "
              "move reader history to a KV store")


def main():
    fig, axes = plt.subplots(2, 1, figsize=(7.2, 5.4), dpi=220)
    part1(axes[0]); part2(axes[1])
    fig.subplots_adjust(left=0.01, right=0.99, top=0.98, bottom=0.01, hspace=0.18)
    out = OUT / "diagram.png"
    fig.savefig(out, facecolor="white")
    print("wrote", out)


if __name__ == "__main__":
    main()
