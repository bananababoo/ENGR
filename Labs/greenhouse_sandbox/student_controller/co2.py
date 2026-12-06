"""CO2 valve control for the GHU-2 greenhouse (percent open, 0 to 100).

Owner: Evan
"""

from .helpers import _clamp

k_p = 0.1

def control_co2(readings, setpoints, dt: float, state: dict) -> float:
    """Return the CO2 valve opening for this tick, a number in [0, 100].

    Parameters
    ----------
    readings : SensorReadings
        temperature_c, rh_pct, co2_ppm_primary (K30), co2_ppm_backup (SCD41),
        soil_vwc, par_umol_m2_s.
    setpoints : Setpoints
        temperature_c (day and night aware), co2_ppm, rh_pct, soil_vwc,
        is_daytime.
    dt : float
        The length of this tick in seconds (60 by default).
    state : dict
        A plain dictionary you may use to remember values between ticks.
        All four actuator files share this one dictionary, so start every
        key you use with this file's name (for example, state["co2_total"]).
        Two files that both write state["total"] overwrite each other.

    Returns
    -------
    float
        CO2 valve opening percent, from 0 to 100.
    """
    p = readings.co2_ppm_primary
    b = readings.co2_ppm_backup

    if state.get("co2_p_last") == p:
        state["co2_p_stale"] = (state.get("co2_p_stale", 0) + 1)
    else:
        state["co2_p_stale"] = 0
    state["co2_p_last"] = p

    if state.get("co2_b_last") == b:
        state["co2_b_stale"] = (state.get("co2_b_stale", 0) + 1)
    else:
        state["co2_b_stale"] = 0
    state["co2_b_last"] = b

    p_ok = state["co2_p_stale"] < 3
    b_ok = state["co2_b_stale"] < 3

    if p_ok and b_ok and abs(p - b) > 200:
        co2 = min(p, b) #when who knows what is going on, trust the lower one
    elif p_ok and b_ok:
        co2 = 0.5 * (p + b)
    elif p_ok:
        co2 = p
    else:
        co2 = b

    return _clamp((setpoints.co2_ppm - co2) * k_p, 0.0, 100.0)