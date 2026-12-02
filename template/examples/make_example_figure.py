#!/usr/bin/env python3
"""Draw the example figure used by examples/unit_case (keeps the repo text-only)."""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

here = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(here, "unit_case", "materials", "figure1.png")
os.makedirs(os.path.dirname(out), exist_ok=True)
t = [0, 15, 30, 45, 60]
c = [1.0, 0.62, 0.31, 0.11, 0.02]
fig, ax = plt.subplots(figsize=(4.2, 2.9), dpi=300)
ax.plot(t, c, "-o", color="#0072B2", ms=4, lw=1.4)
ax.set_xlabel("time (min)"); ax.set_ylabel("C/C$_0$"); ax.set_ylim(0, 1.05)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
fig.tight_layout(); fig.savefig(out); print(out)
