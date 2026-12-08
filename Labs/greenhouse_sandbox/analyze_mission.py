"""Mission analysis and plotting script for GHU-2 Milestone 4 (Section 19.4.5).

Runs the 30-sol Martian greenhouse simulation with Milestone 4 sensor faults
across multiple seeds, summarizes per-sol performance into ``per_sol_metrics.csv``,
produces diagnostic plots, and prints a labeled scoreboard comparing
``SimulationResult`` acceptance metrics against log-derived metrics.

Course Number: ENGR 13100
Team: 02
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

_SANDBOX_DIR = Path(__file__).resolve().parent
if str(_SANDBOX_DIR) not in sys.path:
    sys.path.insert(0, str(_SANDBOX_DIR))

from martian_greenhouse_sim.constants import M4_SENSOR_FAULTS, SOL_SECONDS
from martian_greenhouse_sim.simulation import (
    SimulationResult,
    load_student_controller,
    load_student_hardware,
    run_simulation,
)

SEEDS: tuple[int, ...] = (42, 7, 1234)
DAYS: int = 30
DT_TOLERANCE_S: float = 60.0

TEMP_DAY_C: float = 23.0
TEMP_NIGHT_C: float = 18.0
TEMP_BAND_C: float = 2.0
CO2_LOW_PPM: float = 800.0
CO2_HIGH_PPM: float = 1000.0

METRIC_COLUMNS: list[str] = [
    "seed",
    "sol",
    "mean_temp_error_c",
    "pct_temp_in_band",
    "pct_co2_in_band",
    "energy_kwh",
    "storm",
    "k30_frozen_min",
    "scd41_drift_min",
]


def setpoint_c(time_s: float) -> float:
    """Return the active temperature setpoint (deg C) at simulation time ``time_s``.

    The simulator classifies a moment as daytime when
    ``sin(2 * pi * time_s / SOL_SECONDS - pi / 2) > 0`` (23.0 deg C day,
    18.0 deg C night).
    """
    phase = 2.0 * math.pi * time_s / SOL_SECONDS - math.pi / 2.0
    return TEMP_DAY_C if math.sin(phase) > 0.0 else TEMP_NIGHT_C


def find_windows(flags, times) -> list[tuple[float, float]]:
    """Return ``(start_time, end_time)`` tuples for every contiguous run of True flags.

    Parameters
    ----------
    flags : iterable of bool
        Boolean indicator values (e.g., ``dust_storm_active``).
    times : iterable of float
        Timestamps corresponding to each flag entry (in seconds or sols).
    """
    windows: list[tuple[float, float]] = []
    in_window = False
    start_time = 0.0
    last_time = 0.0

    for flag, time_val in zip(flags, times):
        active = bool(flag)
        current_time = float(time_val)
        if active and not in_window:
            in_window = True
            start_time = current_time
        elif not active and in_window:
            windows.append((start_time, last_time))
            in_window = False
        last_time = current_time

    if in_window:
        windows.append((start_time, last_time))

    return windows


def summarize_sol(rows: pd.DataFrame) -> dict[str, object]:
    """Compute per-sol tracking, energy, and fault metrics for one complete sol.

    Parameters
    ----------
    rows : pandas.DataFrame
        Log rows belonging to a single complete sol.
    """
    sol_num = int(rows["time_s"].iloc[0] // SOL_SECONDS)
    setpoints = rows["time_s"].apply(setpoint_c)
    temp_diff = (rows["t_in_c"] - setpoints).abs()

    dt_s = rows["interval_end_s"] - rows["interval_start_s"]
    co2_in_band = (rows["co2_ppm"] >= CO2_LOW_PPM) & (
        rows["co2_ppm"] <= CO2_HIGH_PPM
    )
    storm_active = rows["dust_storm_active"].astype(bool)
    k30_frozen = rows["co2_freeze_active"].astype(bool)
    scd41_drift = rows["scd41_drift_active"].astype(bool)

    summary: dict[str, object] = {}
    if "seed" in rows.columns:
        summary["seed"] = int(rows["seed"].iloc[0])

    summary.update(
        {
            "sol": sol_num,
            "mean_temp_error_c": float(temp_diff.mean()),
            "pct_temp_in_band": float((temp_diff <= TEMP_BAND_C).mean() * 100.0),
            "pct_co2_in_band": float(co2_in_band.mean() * 100.0),
            "energy_kwh": float((rows["electrical_w"] * dt_s).sum() / 3_600_000.0),
            "storm": bool(storm_active.any()),
            "k30_frozen_min": float(dt_s[k30_frozen].sum() / 60.0),
            "scd41_drift_min": float(dt_s[scd41_drift].sum() / 60.0),
        }
    )
    return summary


def fly_missions(seeds: tuple[int, ...]) -> dict[int, SimulationResult]:
    """Run 30-sol Milestone 4 simulations for each seed and save CSV mission logs."""
    controller = load_student_controller(search_dirs=["."])
    hardware = load_student_hardware(search_dirs=["."])
    results: dict[int, SimulationResult] = {}

    for seed in seeds:
        result = run_simulation(
            days=DAYS,
            seed=seed,
            controller_cls=controller,
            hardware=hardware,
            log_records=True,
            sensor_overrides=M4_SENSOR_FAULTS,
        )
        log_path = _SANDBOX_DIR / f"mission_log_{seed}.csv"
        with open(log_path, "w", newline="", encoding="utf-8") as fh:
            fh.write(result.to_csv())
        results[seed] = result

    return results


def analyze_logs(
    seeds: tuple[int, ...],
) -> tuple[pd.DataFrame, dict[int, pd.DataFrame], dict[int, dict[str, list[tuple[float, float]]]]]:
    """Load saved mission logs, find fault/storm windows, and compute per-sol metrics."""
    logs: dict[int, pd.DataFrame] = {}
    windows_by_seed: dict[int, dict[str, list[tuple[float, float]]]] = {}
    metric_rows: list[dict[str, object]] = []

    for seed in seeds:
        df = pd.read_csv(_SANDBOX_DIR / f"mission_log_{seed}.csv")
        logs[seed] = df
        windows_by_seed[seed] = {
            "storm": find_windows(df["dust_storm_active"], df["sol"]),
            "k30_freeze": find_windows(df["co2_freeze_active"], df["sol"]),
            "scd41_drift": find_windows(df["scd41_drift_active"], df["sol"]),
        }

        df["sol_num"] = (df["time_s"] // SOL_SECONDS).astype(int)
        for sol_num, sol_rows in df.groupby("sol_num", sort=True):
            sol_elapsed = float(sol_rows["interval_end_s"].max()) - float(sol_num) * SOL_SECONDS
            if sol_elapsed < SOL_SECONDS - DT_TOLERANCE_S:
                continue
            row_summary = summarize_sol(sol_rows)
            row_summary["seed"] = seed
            metric_rows.append(row_summary)

    per_sol_df = pd.DataFrame(metric_rows)[METRIC_COLUMNS]
    per_sol_df.to_csv(_SANDBOX_DIR / "per_sol_metrics.csv", index=False)
    return per_sol_df, logs, windows_by_seed


def _shade_windows(
    ax: plt.Axes,
    windows: list[tuple[float, float]],
    color: str,
    alpha: float,
    label: str,
) -> None:
    """Shade time windows on ``ax`` while adding only one legend label."""
    for idx, (start_sol, end_sol) in enumerate(windows):
        ax.axvspan(
            start_sol,
            end_sol,
            color=color,
            alpha=alpha,
            label=label if idx == 0 else None,
        )


def generate_plots(
    logs: dict[int, pd.DataFrame],
    windows_by_seed: dict[int, dict[str, list[tuple[float, float]]]],
    per_sol_df: pd.DataFrame,
    primary_seed: int = 42,
) -> None:
    """Generate and save the required diagnostic plots as PNG files."""
    df = logs[primary_seed]
    windows = windows_by_seed[primary_seed]
    setpoints = df["time_s"].apply(setpoint_c)

    # 1. Temperature tracking vs setpoint
    fig, ax = plt.subplots(figsize=(11, 5))
    _shade_windows(ax, windows["storm"], color="tab:orange", alpha=0.18, label="Dust Storm")
    ax.fill_between(
        df["sol"],
        setpoints - TEMP_BAND_C,
        setpoints + TEMP_BAND_C,
        color="tab:green",
        alpha=0.18,
        label="±2 °C Target Band",
    )
    ax.plot(
        df["sol"],
        setpoints,
        color="tab:green",
        linestyle="--",
        linewidth=1.1,
        label="Setpoint (23 °C Day / 18 °C Night)",
    )
    ax.plot(
        df["sol"],
        df["t_in_c"],
        color="tab:blue",
        linewidth=0.9,
        label="Internal Temperature (t_in_c)",
    )
    ax.set_title(f"GHU-2 Internal Temperature Tracking vs. Setpoint (Seed {primary_seed})")
    ax.set_xlabel("Mission Time (sols)")
    ax.set_ylabel("Temperature (°C)")
    ax.set_xlim(0, DAYS)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=8, framealpha=0.9)
    fig.savefig(_SANDBOX_DIR / "plot_temperature_tracking.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 2. CO2 concentration and sensor readings during faults
    fig, ax = plt.subplots(figsize=(11, 5))
    _shade_windows(ax, windows["k30_freeze"], color="tab:purple", alpha=0.18, label="K30 Freeze Window")
    _shade_windows(ax, windows["scd41_drift"], color="tab:red", alpha=0.15, label="SCD41 Drift Window")
    ax.axhspan(CO2_LOW_PPM, CO2_HIGH_PPM, color="tab:green", alpha=0.12, label="800–1000 ppm Target Band")
    ax.plot(df["sol"], df["co2_k30_reading"], color="tab:orange", linewidth=0.75, alpha=0.8, label="K30 Reading (co2_k30_reading)")
    ax.plot(df["sol"], df["co2_scd41_reading"], color="tab:red", linewidth=0.75, alpha=0.75, label="SCD41 Reading (co2_scd41_reading)")
    ax.plot(df["sol"], df["co2_ppm"], color="tab:blue", linewidth=1.1, label="Actual CO2 (co2_ppm)")
    ax.set_title(f"GHU-2 CO2 Concentration and Sensor Readings During Faults (Seed {primary_seed})")
    ax.set_xlabel("Mission Time (sols)")
    ax.set_ylabel("CO2 Concentration (ppm)")
    ax.set_xlim(0, DAYS)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=8, ncol=2, framealpha=0.9)
    fig.savefig(_SANDBOX_DIR / "plot_co2_sensors.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 3. Actuator effort traces
    fig, (ax_top, ax_bot) = plt.subplots(2, 1, figsize=(11, 6.5), sharex=True)
    _shade_windows(ax_top, windows["storm"], color="tab:orange", alpha=0.18, label="Dust Storm")
    ax_top.plot(df["sol"], df["heater_pct"], color="tab:red", linewidth=0.8, label="Heater Power (heater_pct)")
    ax_top.plot(df["sol"], df["led_pct"], color="tab:olive", linewidth=0.8, label="LED Intensity (led_pct)")
    ax_top.set_title(f"GHU-2 Actuator Control Effort Across Mission (Seed {primary_seed})")
    ax_top.set_ylabel("Thermal & Lighting Effort (%)")
    ax_top.set_ylim(-5, 105)
    ax_top.grid(True, alpha=0.3)
    ax_top.legend(loc="upper right", fontsize=8, framealpha=0.9)

    _shade_windows(ax_bot, windows["storm"], color="tab:orange", alpha=0.18, label="Dust Storm")
    ax_bot.plot(df["sol"], df["co2_valve_pct"], color="tab:blue", linewidth=0.8, label="CO2 Valve Opening (co2_valve_pct)")
    ax_bot.plot(df["sol"], df["pump_pct"], color="tab:cyan", linewidth=0.9, label="Irrigation Pump Speed (pump_pct)")
    ax_bot.set_xlabel("Mission Time (sols)")
    ax_bot.set_ylabel("Gas & Water Effort (%)")
    ax_bot.set_ylim(-5, 105)
    ax_bot.set_xlim(0, DAYS)
    ax_bot.grid(True, alpha=0.3)
    ax_bot.legend(loc="upper right", fontsize=8, framealpha=0.9)
    fig.savefig(_SANDBOX_DIR / "plot_actuator_effort.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 4. Per-sol comparison across missions: energy_kwh
    fig, ax = plt.subplots(figsize=(10, 5))
    for seed in SEEDS:
        sub = per_sol_df[per_sol_df["seed"] == seed]
        ax.plot(sub["sol"], sub["energy_kwh"], marker="o", markersize=3.5, linewidth=1.4, label=f"Seed {seed}")
    ax.set_title("Per-Sol Electrical Energy Consumption Across Missions")
    ax.set_xlabel("Sol Number (sols)")
    ax.set_ylabel("Electrical Energy per Sol (kWh)")
    ax.set_xlim(-0.5, DAYS - 0.5)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=9, framealpha=0.9)
    fig.savefig(_SANDBOX_DIR / "plot_per_sol_comparison.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 5. Additional per-sol comparison: pct_temp_in_band
    fig, ax = plt.subplots(figsize=(10, 5))
    for seed in SEEDS:
        sub = per_sol_df[per_sol_df["seed"] == seed]
        ax.plot(sub["sol"], sub["pct_temp_in_band"], marker="s", markersize=3.5, linewidth=1.4, label=f"Seed {seed}")
    ax.set_title("Per-Sol Temperature Band Compliance (±2 °C) Across Missions")
    ax.set_xlabel("Sol Number (sols)")
    ax.set_ylabel("Ticks Within ±2 °C of Setpoint (%)")
    ax.set_xlim(-0.5, DAYS - 0.5)
    ax.set_ylim(0, 105)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="lower right", fontsize=9, framealpha=0.9)
    fig.savefig(_SANDBOX_DIR / "plot_per_sol_temp_band.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def print_scoreboard(
    results: dict[int, SimulationResult],
    per_sol_df: pd.DataFrame,
    windows_by_seed: dict[int, dict[str, list[tuple[float, float]]]],
) -> None:
    """Print labeled acceptance-test and log-derived scoreboards across missions."""
    print("=" * 76)
    print("SCOREBOARD 1: Headline Acceptance Metrics (from SimulationResult, end-of-interval)")
    print("=" * 76)
    header = f"{'Seed':>6} | {'Mean Temp Err (°C)':>18} | {'CO2 In Band (%)':>15} | {'Sols Survived':>13} | {'Launch Mass (kg)':>16}"
    print(header)
    print("-" * len(header))

    temp_errs: list[float] = []
    co2_pcts: list[float] = []
    sols_list: list[float] = []
    masses: list[float] = []

    for seed in SEEDS:
        res = results[seed]
        co2_pct = res.co2_in_range_fraction * 100.0
        temp_errs.append(res.mean_temp_error_c)
        co2_pcts.append(co2_pct)
        sols_list.append(res.sols_survived)
        masses.append(res.launch_mass_kg)
        print(
            f"{seed:>6} | {res.mean_temp_error_c:>18.3f} | {co2_pct:>15.2f} | "
            f"{res.sols_survived:>13.2f} | {res.launch_mass_kg:>16.1f}"
        )

    print("-" * len(header))
    print(
        f"{'WORST':>6} | {max(temp_errs):>18.3f} | {min(co2_pcts):>15.2f} | "
        f"{min(sols_list):>13.2f} | {max(masses):>16.1f}"
    )
    print("Targets: Mean Temp Err < 2.5 °C | CO2 In Band >= 65.0 % | Sols >= 28.0 | Launch Mass <= 600.0 kg")

    print("\n" + "=" * 76)
    print("SCOREBOARD 2: Log-Derived Summary (from per_sol_metrics.csv, start-of-interval)")
    print("=" * 76)
    log_header = (
        f"{'Seed':>6} | {'Mean Temp Err':>13} | {'Temp ±2°C (%)':>13} | "
        f"{'CO2 Band (%)':>12} | {'Max kWh':>8} | {'Storm Sols':>10} | {'K30 (min)':>9} | {'SCD41 (min)':>11}"
    )
    print(log_header)
    print("-" * len(log_header))

    for seed in SEEDS:
        sub = per_sol_df[per_sol_df["seed"] == seed]
        storm_wins = windows_by_seed[seed]["storm"]
        storm_str = (
            f"{storm_wins[0][0]:.2f}-{storm_wins[0][1]:.2f}" if storm_wins else "None"
        )
        print(
            f"{seed:>6} | {sub['mean_temp_error_c'].mean():>13.3f} | "
            f"{sub['pct_temp_in_band'].mean():>13.2f} | "
            f"{sub['pct_co2_in_band'].mean():>12.2f} | "
            f"{sub['energy_kwh'].max():>8.2f} | "
            f"{storm_str:>10} | "
            f"{sub['k30_frozen_min'].sum():>9.1f} | "
            f"{sub['scd41_drift_min'].sum():>11.1f}"
        )


def main() -> None:
    """Fly missions, compute per-sol metrics, generate plots, and print scoreboard."""
    results = fly_missions(SEEDS)
    per_sol_df, logs, windows_by_seed = analyze_logs(SEEDS)
    generate_plots(logs, windows_by_seed, per_sol_df, primary_seed=42)
    print_scoreboard(results, per_sol_df, windows_by_seed)


if __name__ == "__main__":
    main()
