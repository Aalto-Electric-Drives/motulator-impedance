"""Frequency sweep by signal injection."""

import multiprocessing as mp
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from os import environ
from time import time
from typing import Any

import numpy as np
from motulator.common.model import Simulation, SimulationResults
from motulator.common.utils import harmonics

STEPS_PER_PERIOD = 10  # Minimum number of solver steps per excitation period
# Fourier coefficients of the Blackman window, normalized by its mean
WINDOW = np.array([0.04, -0.25, 0.42, -0.25, 0.04]) / 0.42

# Task of a worker process, set by the pool initializer. The task contains the model
# and the control system, which are thus passed to each worker process once, not for
# each excitation. If the worker processes are forked, the task is not pickled at all.
_task: Callable[[Any], Any] | None = None


def _init_worker(task: Callable[[Any], Any]) -> None:
    global _task  # noqa: PLW0603
    _task = task


def _run_task(excitation: Any) -> Any:
    assert _task is not None
    return _task(excitation)


def simulate(
    mdl: Any, ctrl: Any, t_stop: float, N_eval: int, f_e: float | None = None
) -> SimulationResults:
    """
    Simulate the system, raising an error if the simulation fails.

    With the excitation frequency `f_e` (Hz), the step size of the solver is limited
    to resolve the response to the excitation, which is computed analytically, also at
    frequencies near the sampling frequency.

    """
    max_step = None if f_e is None else 1 / (STEPS_PER_PERIOD * f_e)
    sim = Simulation(mdl, ctrl, show_progress=False, max_step=max_step)
    res = sim.simulate(t_stop=t_stop, N_eval=N_eval)
    if not res.success:
        raise RuntimeError(f"The simulation failed at {mdl.t0:.4g} s, see the warning")
    return res


def sampling_period(res: SimulationResults) -> float:
    """Sampling period (s) of the control system in the simulation results."""
    return float(np.min(np.diff(res.ctrl.t)))


def evaluation_points(N_eval: int, f_e: float, T_s: float) -> int:
    """
    Number of evaluation points per integration interval, at least `N_eval`.

    The points are dense enough to resolve the excitation at the frequency `f_e` (Hz)
    in the results, i.e., at least `STEPS_PER_PERIOD` points per excitation period,
    the interval being at most the sampling period `T_s` (s).

    """
    return max(N_eval, int(np.ceil(STEPS_PER_PERIOD * f_e * T_s)))


# %%
def dft(
    t: np.ndarray, x: np.ndarray, f_e: float, n_periods: int, window: bool
) -> complex:
    """
    Fourier coefficient of a signal at the excitation frequency.

    The coefficient is computed over the last `n_periods` periods of the excitation
    frequency `f_e` (Hz). The Blackman window suppresses the leakage from the
    components that are not periodic in this time span, e.g., a decaying transient. It
    is applied to the coefficients at the excitation frequency and at the two frequency
    bins on both sides of it, so at least three periods are needed.

    """
    f_0 = f_e / n_periods  # Width of the frequency bins
    if not window:
        return harmonics(t, x, f_0, n_periods)
    if n_periods < 3:
        raise ValueError("The window needs a time span of at least three periods")
    k = np.arange(-2, 3)
    w = WINDOW * np.exp(2j * np.pi * k * f_0 * t[-1])  # The window ends at t[-1]
    return w @ harmonics(t, x, f_0, n_periods + k)


def run_frequency_sweep(
    task: Callable[[Any], Any], excitations: Sequence[Any], multiprocess: bool = True
) -> list[Any]:
    """
    Run the measurement task for each excitation and print the progress.

    Parameters
    ----------
    task : Callable[[Any], Any]
        Measurement at a single excitation.
    excitations : Sequence[Any]
        Excitations, e.g., frequencies and amplitudes.
    multiprocess : bool, optional
        If True, the excitations are simulated in parallel using all available CPU
        cores, defaults to True.

    Returns
    -------
    list[Any]
        Results in the order of the excitations.

    """
    show_progress = environ.get("BUILDING_DOCS") != "1"
    if show_progress:
        print("Start the frequency sweep...")
    t_start = time()
    results = []
    with (
        mp.Pool(initializer=_init_worker, initargs=(task,))
        if multiprocess
        else nullcontext()
    ) as pool:
        mapped = pool.imap(_run_task, excitations) if pool else map(task, excitations)
        for k, result in enumerate(mapped, start=1):
            results.append(result)
            if show_progress:
                print(f"\rFrequencies simulated: {k}/{len(excitations)}", end="")
    if show_progress:
        print(f"\nExecution time: {(time() - t_start):.2f} s")
    return results
