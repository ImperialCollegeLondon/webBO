"""Benchmark the website BO backend (website/bo_integration.py) on a 2-D test landscape.

Drives run_bo / rerun_bo exactly as the website does, then plots
  1. the 3-D objective surface with every evaluated point, and
  2. a convergence plot (observed value, best-so-far, true optimum).

Usage:
    python bo_landscape_demo.py --function peaks --iterations 30 --acq EI
    python bo_landscape_demo.py --mode MIN   # minimise instead
"""
import argparse
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# Load bo_integration directly so the Flask app in website/__init__.py isn't imported.
_spec = importlib.util.spec_from_file_location(
    "bo_integration", Path(__file__).parent / "website" / "bo_integration.py"
)
bo_integration = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bo_integration)


def peaks(x, y):
    """MATLAB 'peaks' plus ripples: several local maxima, one global maximum."""
    base = (
        3 * (1 - x) ** 2 * np.exp(-(x**2) - (y + 1) ** 2)
        - 10 * (x / 5 - x**3 - y**5) * np.exp(-(x**2) - y**2)
        - 1 / 3 * np.exp(-((x + 1) ** 2) - y**2)
    )
    return base + 0.6 * np.sin(2.5 * x) * np.cos(2.5 * y)


def ackley(x, y):
    """Negated Ackley: a single sharp global maximum (0 at the origin) in a sea of bumps."""
    return -(
        -20 * np.exp(-0.2 * np.sqrt(0.5 * (x**2 + y**2)))
        - np.exp(0.5 * (np.cos(2 * np.pi * x) + np.cos(2 * np.pi * y)))
        + np.e
        + 20
    )


def rastrigin(x, y):
    """Negated Rastrigin: a regular grid of local maxima, global maximum 0 at the origin."""
    return -(20 + x**2 - 10 * np.cos(2 * np.pi * x) + y**2 - 10 * np.cos(2 * np.pi * y))


LANDSCAPES = {
    "peaks": (peaks, (-3.0, 3.0)),
    "ackley": (ackley, (-5.0, 5.0)),
    "rastrigin": (rastrigin, (-5.12, 5.12)),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--function", choices=LANDSCAPES, default="rastrigin")
    parser.add_argument("--iterations", type=int, default=30, help="number of BO rounds")
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--mode", choices=["MAX", "MIN"], default="MAX", help="maximise or minimise the landscape")
    parser.add_argument("--acq", default="EI", help="acquisition function passed as expt_info.acqFunc")
    parser.add_argument("--noise", type=float, default=0.0, help="std of Gaussian noise added to measurements")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default="bo_landscape", help="prefix for the saved PNGs")
    parser.add_argument("--no-show", action="store_true", help="save the figures without opening windows")
    args = parser.parse_args()

    np.random.seed(args.seed)
    func, (lo, hi) = LANDSCAPES[args.function]
    target = "objective"

    # Same structure the website stores in Experiment.variables.
    variables = {
        "x": {"parameter-type": "cont", "min": lo, "max": hi},
        "y": {"parameter-type": "cont", "min": lo, "max": hi},
    }
    expt_info = SimpleNamespace(variables=json.dumps(variables), acqFunc=args.acq)

    # Dense grid for plotting and for locating the true optimum.
    grid = np.linspace(lo, hi, 400)
    X, Y = np.meshgrid(grid, grid)
    Z = func(X, Y)
    minimise = args.mode == "MIN"
    i_opt = np.unravel_index(np.argmin(Z) if minimise else np.argmax(Z), Z.shape)
    x_opt, y_opt, z_opt = X[i_opt], Y[i_opt], Z[i_opt]

    def measure(recs):
        recs = recs.copy()
        recs[target] = func(recs["x"].to_numpy(), recs["y"].to_numpy())
        recs[target] += args.noise * np.random.randn(len(recs))
        return recs

    # Round 0: fresh campaign (random initial recommendation).
    recs, campaign = bo_integration.run_bo(expt_info, target, opt_type=args.mode, batch_size=args.batch_size)
    campaign_entry = SimpleNamespace(campaign_info=campaign.to_json())
    history = measure(recs).assign(iteration=0)
    best_of = (lambda s: s.min()) if minimise else (lambda s: s.max())
    print(f"iter   0 | best {best_of(history[target]):9.4f}")

    # Subsequent rounds: rebuild the campaign from JSON with all data so far, as the DB flow would.
    for it in range(1, args.iterations + 1):
        recs = bo_integration.rerun_bo(campaign_entry, history.drop(columns="iteration"), batch_size=args.batch_size)
        history = pd.concat([history, measure(recs).assign(iteration=it)], ignore_index=True)
        print(f"iter {it:3d} | x={recs['x'].iloc[0]:7.3f} y={recs['y'].iloc[0]:7.3f} "
              f"| best {best_of(history[target]):9.4f} (optimum {z_opt:.4f})")

    best = history.loc[history[target].idxmin() if minimise else history[target].idxmax()]
    print(f"\nBest found: x={best['x']:.4f}, y={best['y']:.4f}, f={best[target]:.4f}")
    print(f"True optimum: x={x_opt:.4f}, y={y_opt:.4f}, f={z_opt:.4f}")
    print(f"Simple regret: {abs(z_opt - best[target]):.4g}")

    # ---- 3-D landscape ----
    fig = plt.figure(figsize=(14, 6))
    ax3d = fig.add_subplot(1, 2, 1, projection="3d")
    ax3d.plot_surface(X, Y, Z, cmap="viridis", alpha=0.6, linewidth=0, antialiased=True, rstride=4, cstride=4)
    sc = ax3d.scatter(history["x"], history["y"], history[target], c=history["iteration"],
                      cmap="autumn", s=30, edgecolor="k", depthshade=False)
    ax3d.scatter([x_opt], [y_opt], [z_opt], marker="*", s=300, c="cyan", edgecolor="k", label="true optimum")
    ax3d.scatter([best["x"]], [best["y"]], [best[target]], marker="X", s=200, c="red", edgecolor="k", label="best found")
    ax3d.set(xlabel="x", ylabel="y", zlabel=target, title=f"{args.function} landscape ({args.mode.lower()}imise)")
    ax3d.legend(loc="upper left")

    ax2d = fig.add_subplot(1, 2, 2)
    cf = ax2d.contourf(X, Y, Z, levels=40, cmap="viridis")
    fig.colorbar(cf, ax=ax2d, label=target)
    ax2d.plot(history["x"], history["y"], "-", color="white", lw=0.8, alpha=0.6)
    ax2d.scatter(history["x"], history["y"], c=history["iteration"], cmap="autumn", s=35, edgecolor="k", zorder=3)
    ax2d.scatter(x_opt, y_opt, marker="*", s=300, c="cyan", edgecolor="k", zorder=4)
    ax2d.scatter(best["x"], best["y"], marker="X", s=200, c="red", edgecolor="k", zorder=4)
    ax2d.set(xlabel="x", ylabel="y", title="Top view (colour = iteration)", aspect="equal")
    fig.colorbar(sc, ax=ax2d, label="iteration", location="left", pad=0.12)
    fig.tight_layout()
    fig.savefig(f"{args.out}_surface.png", dpi=150)

    # ---- Convergence ----
    per_iter = history.groupby("iteration")[target]
    best_so_far = per_iter.min().cummin() if minimise else per_iter.max().cummax()
    fig2, (ax_c, ax_r) = plt.subplots(1, 2, figsize=(12, 4.5))
    ax_c.plot(history["iteration"], history[target], "o", alpha=0.5, label="observed")
    ax_c.plot(best_so_far.index, best_so_far.values, "-", lw=2, label="best so far")
    ax_c.axhline(z_opt, ls="--", color="k", label="true optimum")
    ax_c.set(xlabel="iteration", ylabel=target, title="Convergence")
    ax_c.legend()

    regret = np.maximum(np.abs(z_opt - best_so_far.values), 1e-12)
    ax_r.semilogy(best_so_far.index, regret, "-o", ms=3)
    ax_r.set(xlabel="iteration", ylabel="simple regret (log)", title="Regret: |optimum − best so far|")
    ax_r.grid(True, which="both", alpha=0.3)
    fig2.tight_layout()
    fig2.savefig(f"{args.out}_convergence.png", dpi=150)

    print(f"Saved {args.out}_surface.png and {args.out}_convergence.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
