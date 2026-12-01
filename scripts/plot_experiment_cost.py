"""Draw the cost/quality plot in the manuscript (requires Matplotlib)."""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "data/experiments/final_evaluation/metrics.csv"
OUTPUT = ROOT / "reports/figures/sciaudit_final_cost_accuracy.pdf"

with TABLE.open(encoding="utf-8", newline="") as file:
    rows = [r for r in csv.DictReader(file) if r["cost_rub"]]

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "pdf.fonttype": 42})
fig, ax = plt.subplots(figsize=(4.5, 2.45), layout="constrained")
styles = {
    "one_pass_api": ("#4f738b", "o", "API: один запрос"),
    "project_agent": ("#037864", "D", "Агенты SciAudit"),
}
for kind, (color, marker, label) in styles.items():
    group = [r for r in rows if r["kind"] == kind]
    ax.scatter([float(r["cost_rub"]) for r in group], [int(r["verdict_matches"]) for r in group],
               s=33, color=color, marker=marker, edgecolor="white", linewidth=.5, label=label, zorder=3)
ax.set(xscale="log", xlim=(1.1, 190), ylim=(30.5, 37.05),
       xlabel="Стоимость прогона, ₽ (логарифмическая шкала)",
       ylabel="Совпавшие вердикты из 36", yticks=[31, 32, 34, 35, 36])
ax.xaxis.set_major_locator(FixedLocator([1.5, 3, 10, 30, 100]))
ax.xaxis.set_major_formatter(FuncFormatter(lambda n, _: f"{n:g}".replace(".", ",")))
ax.xaxis.set_minor_locator(NullLocator())
ax.grid(color="#e0e5e9", linewidth=.65)
ax.axhline(34, color="#8f674a", linewidth=1, linestyle=(0, (3, 3)))
ax.spines[["top", "right"]].set_visible(False)
ax.legend(loc="lower right", frameon=False, fontsize=8)
labels = {
    "bm25_v1": ("v1", (6, -1)),
    "table_aware_v2": ("v2", (4, 8)),
    "glm53_flash_low": ("GLM Low", (-6, 8)),
    "deepseek_streamlake_low": ("DeepSeek Low", (7, 7)),
}
for row in rows:
    if row["run"] in labels:
        label, offset = labels[row["run"]]
        ax.annotate(label, (float(row["cost_rub"]), int(row["verdict_matches"])),
                    xytext=offset, textcoords="offset points", fontsize=7.6,
                    ha="right" if row["run"]=="glm53_flash_low" else "left")
fig.savefig(OUTPUT)
