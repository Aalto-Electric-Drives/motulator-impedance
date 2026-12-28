"""
Output admittance of grid converters.

The output admittance of the converter at the point of common coupling (PCC) is
measured from simulations by a frequency sweep [#Maa2026]_: the PCC voltage is imposed
by a stiff source, and small-signal voltage excitations are injected in the d- and
q-axes one frequency at a time. The admittance is the basis of impedance-based
stability analysis, e.g., through its passivity.

References
----------
.. [#Maa2026] Määttä, Kukkola, Seppänen, Hinkkanen, "Open-source Python tool for grid
   converter output admittance identification," 2026,
   https://arxiv.org/abs/2607.10653

"""

from copy import deepcopy
from dataclasses import dataclass
from functools import partial
from typing import Any, Literal

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.patches import Circle
from motulator.common.utils import harmonics, set_style
from motulator.grid import control, model, utils

from motulator_impedance._sweep import (
    dft,
    evaluation_points,
    run_frequency_sweep,
    sampling_period,
    simulate,
)


# %%
@dataclass
class OutputAdmittance:
    """
    Measured output admittance.

    Contains fields for excitation signal frequency `f_e`, elements of the output
    admittance matrix `[[Y_dd, Y_qd], [Y_dq, Y_qq]]`, and the following operating-point
    vectors (in synchronous coordinates aligned with the PCC voltage): grid current
    `i_g0`, grid voltage `e_g0`, PCC voltage `u_g0` and converter voltage `u_c0`. The
    results can be saved, e.g., by ``scipy.io.savemat(path, dataclasses.asdict(res))``.

    """

    f_e: np.ndarray
    Y_dd: np.ndarray
    Y_qd: np.ndarray
    Y_dq: np.ndarray
    Y_qq: np.ndarray
    i_g0: complex
    e_g0: complex
    u_g0: complex
    u_c0: complex


# %%
def _operating_point(
    mdl: model.GridConverterSystem[Any, Any, model.ThreePhaseSource],
    ctrl: control.GridConverterControlSystem,
    t0: float,
    N_eval: int,
    n_periods: int,
) -> tuple[
    model.GridConverterSystem, control.GridConverterControlSystem, np.ndarray, float
]:
    """
    Simulate the system to the operating point.

    Returns the measurement model and its control system at the operating point, the
    vectors `i_g0`, `e_g0`, `u_g0`, and `u_c0`, and the sampling period (s).

    """
    # Simulate the original system to the operating point, with the grid frequency
    # of the operating point
    w_g = mdl.ac_source.w_g
    w_g = w_g(t0) if callable(w_g) else w_g
    f_g = w_g / (2 * np.pi)
    t_stop = (np.ceil(t0 * f_g) + n_periods) / f_g
    res = simulate(*deepcopy((mdl, ctrl)), t_stop, N_eval)

    # Fundamental-frequency vectors in coordinates aligned with the PCC voltage
    t, filt = res.mdl.t, res.mdl.ac_filter
    signals = (filt.i_g_ab, filt.e_g_ab, filt.u_g_ab, filt.u_c_ab)
    vectors = np.array([harmonics(t, x, f_g / n_periods, n_periods) for x in signals])
    vectors = np.exp(-1j * np.angle(vectors[2])) * vectors

    # The PCC voltage is imposed by a stiff source with signal injection at the
    # operating point: the grid impedance is removed, and the source has the PCC
    # voltage magnitude and the frequency of the operating point. The parts and the
    # control system are copied together, since they refer to each other.
    converter, ac_filter, dc_bus, sensors, ctrl_inj = deepcopy(
        (mdl.converter, mdl.ac_filter, mdl.dc_bus, mdl.sensors, ctrl)
    )
    ac_filter.L_g, ac_filter.R_g = 0.0, 0.0
    ac_source = model.ThreePhaseSourceWithSignalInjection(w_g=w_g, e_g=abs(vectors[2]))
    mdl_inj = model.GridConverterSystem(
        converter, ac_filter, ac_source, dc_bus=dc_bus, sensors=sensors
    )
    simulate(mdl_inj, ctrl_inj, t_stop, N_eval)

    return mdl_inj, ctrl_inj, vectors, sampling_period(res)


def _measure_at_frequency(
    excitation: tuple[float, float],
    mdl0: model.GridConverterSystem,
    ctrl0: control.GridConverterControlSystem,
    T_s: float,
    t1: float,
    N_eval: int,
    n_periods: int,
    window: bool,
) -> np.ndarray:
    """Compute the output admittance matrix at a single frequency."""
    f_e, abs_u_e = excitation
    N_eval = evaluation_points(N_eval, f_e, T_s)
    # The simulations end at the same sampling instant, so their ripples are the same
    t_stop = mdl0.t0 + (np.ceil((t1 + n_periods / f_e) / T_s) - 0.5) * T_s
    # Simulate the system without excitation and with excitation in the d- and q-axes
    X = np.zeros((4, 3), complex)
    for k, u_e in enumerate((0.0, abs_u_e, 1j * abs_u_e)):
        mdl, ctrl = deepcopy((mdl0, ctrl0))
        source = mdl.ac_source
        assert isinstance(source, model.ThreePhaseSourceWithSignalInjection)
        source.f_e, source.u_e = f_e, u_e
        res = simulate(mdl, ctrl, t_stop, N_eval, f_e)
        # Voltage and current in synchronous coordinates
        exp_j_theta_g = res.mdl.ac_source.exp_j_theta_g
        u_g = np.conj(exp_j_theta_g) * res.mdl.ac_filter.u_g_ab
        i_g = np.conj(exp_j_theta_g) * res.mdl.ac_filter.i_g_ab
        signals = (u_g.real, u_g.imag, i_g.real, i_g.imag)
        X[:, k] = [dft(res.mdl.t, x, f_e, n_periods, window) for x in signals]
    # Remove the ripple of the unexcited system
    X = X[:, 1:] - X[:, [0]]
    return -X[2:] @ np.linalg.inv(X[:2])


# %%
def measure_output_admittance(
    mdl: model.GridConverterSystem,
    ctrl: control.GridConverterControlSystem,
    abs_u_e: float,
    freqs: np.ndarray | None = None,
    amplitude_multiplier: float = 5.0,
    t0: float = 1.0,
    t1: float = 0.05,
    N_eval: int = 10,
    n_periods_init: int = 1,
    n_periods_excitation: int = 4,
    use_window: bool = True,
    multiprocess: bool = True,
) -> OutputAdmittance:
    """
    Measure the output admittance of the converter.

    The system is first simulated to the operating point. Then, the output admittance
    of the converter is measured at the PCC: the PCC voltage is imposed by a stiff
    voltage source, whose magnitude and frequency equal those of the operating point,
    and small-signal voltage excitations are injected in the d- and q-axes. The grid
    impedance of `mdl` as well as any time variation and negative-sequence component of
    its source only affect the operating point, whose grid frequency is that of the
    source at `t0`. A DC bus of `mdl` is included in the measurement.

    Parameters
    ----------
    mdl : GridConverterSystem
        Continuous-time system model.
    ctrl : GridConverterControlSystem
        Discrete-time control system.
    abs_u_e : float
        Magnitude of the voltage excitation (V) at the first frequency.
    freqs : ndarray, optional
        Excitation frequencies (Hz) in synchronous coordinates, defaults to 100
        logarithmically spaced frequencies from 1 Hz to 10 kHz.
    amplitude_multiplier : float, optional
        Excitation magnitude at the last frequency relative to the first one, defaults
        to 5. The magnitude changes linearly over the frequency array. Use 1 for a
        constant magnitude.
    t0 : float, optional
        Simulation time (s) for reaching the operating point, defaults to 1.0. A
        time-varying grid frequency must be constant over the last `n_periods_init`
        periods.
    t1 : float, optional
        Additional simulation time (s) for reaching the sinusoidal steady state during
        signal injection, defaults to 0.05.
    N_eval : int, optional
        Number of evenly spaced data points the solver should return for each
        integration interval, i.e., for each sampling period or, if carrier comparison
        is used, for each switching interval, defaults to 10. More points are used at
        high excitation frequencies, so that each excitation period has at least 10
        points.
    n_periods_init : int, optional
        Number of fundamental periods used in calculating the operating-point vectors,
        defaults to 1.
    n_periods_excitation : int, optional
        Number of excitation periods used in calculating the discrete Fourier transform
        (DFT), defaults to 4. At least 3 are needed if `use_window` is True.
    use_window : bool, optional
        If True, a window function is used in calculating the DFT, defaults to True.
    multiprocess : bool, optional
        If True, the frequencies are simulated in parallel using all available CPU
        cores, defaults to True. The model and the control system are copied to the
        worker processes, which can require pickling them. Lambda functions and nested
        functions (e.g., as references) cannot be pickled, but module-level functions
        can. In a script, call the measurement under `if __name__ == "__main__":`,
        as in the examples.

    Returns
    -------
    OutputAdmittance
        Admittance matrix elements and the operating point.

    Notes
    -----
    At each excitation frequency, the system is also simulated without excitation, and
    its ripple, e.g., the switching harmonics, is subtracted from the response.

    Since the control system is sampled, the response has a component also at the
    sampling frequency minus the excitation frequency. Near half the sampling frequency,
    a larger `n_periods_excitation` is needed to separate the two components.

    """
    # A copy of the frequencies, stored in the results
    freqs = np.geomspace(1, 1e4, 100) if freqs is None else np.array(freqs, dtype=float)
    amplitudes = abs_u_e * np.linspace(1.0, amplitude_multiplier, len(freqs))
    mdl0, ctrl0, vectors, T_s = _operating_point(mdl, ctrl, t0, N_eval, n_periods_init)
    task = partial(
        _measure_at_frequency,
        mdl0=mdl0,
        ctrl0=ctrl0,
        T_s=T_s,
        t1=t1,
        N_eval=N_eval,
        n_periods=n_periods_excitation,
        window=use_window,
    )
    excitations = list(zip(freqs, amplitudes, strict=True))
    Y_c = np.array(run_frequency_sweep(task, excitations, multiprocess))
    i_g0, e_g0, u_g0, u_c0 = map(complex, vectors)
    return OutputAdmittance(
        f_e=freqs,
        Y_dd=Y_c[:, 0, 0],
        Y_qd=Y_c[:, 0, 1],
        Y_dq=Y_c[:, 1, 0],
        Y_qq=Y_c[:, 1, 1],
        i_g0=i_g0,
        e_g0=e_g0,
        u_g0=u_g0,
        u_c0=u_c0,
    )


# %%
def plot_output_admittance(
    res: OutputAdmittance,
    form: Literal["polar", "re_im"] = "re_im",
    axes: np.ndarray | None = None,
) -> np.ndarray:
    """
    Plot the elements of the output admittance matrix.

    Parameters
    ----------
    res : OutputAdmittance
        Output admittance.
    form : Literal["polar", "re_im"], optional
        Form of the elements, defaults to "re_im". Options are:
        - "polar": magnitude and phase
        - "re_im": real and imaginary parts
    axes : ndarray, optional
        Axes to plot on, of the shape (4, 2). If not given, a new figure is created.

    Returns
    -------
    ndarray
        Axes of the shape (4, 2), two rows per element, dd and dq left, qd and qq right.

    """
    polar = form == "polar"
    if axes is None:
        latex = plt.rcParams["text.usetex"]
        set_style(latex)  # Keeps the choice of the LaTeX style
        scale = 2 if latex else 1  # The LaTeX figure has the width of two columns
        figsize = [scale * x for x in plt.rcParams["figure.figsize"]]
        sharey = "row" if polar else True
        fig, axs = plt.subplots(
            4, 2, sharex=not polar, sharey=sharey, figsize=figsize, layout="constrained"
        )
        if polar:  # The same limits for all the magnitudes and for all the phases
            axs[2, 0].sharey(axs[0, 0])
            axs[3, 0].sharey(axs[1, 0])
        fig.align_ylabels()
    else:
        axs = axes
    for i, pair in enumerate((("dd", "qd"), ("dq", "qq"))):
        for j, name in enumerate(pair):
            Y, (ax_a, ax_b) = getattr(res, f"Y_{name}"), axs[2 * i : 2 * i + 2, j]
            Y_name = r"Y_\mathrm{" + name + "}"
            if polar:
                ax_a.loglog(res.f_e, np.abs(Y))
                ax_b.semilogx(res.f_e, np.unwrap(np.angle(Y, deg=True), period=360))
                ax_a.set_ylabel(r"$|" + Y_name + r"|$ (S)")
                ax_b.set_ylabel(r"$\angle " + Y_name + r"$ (deg)")
            else:
                ax_a.semilogx(res.f_e, np.real(Y))
                ax_b.semilogx(res.f_e, np.imag(Y))
                ax_a.set_ylabel(r"$\mathrm{Re}\{" + Y_name + r"\}$ (S)")
                ax_b.set_ylabel(r"$\mathrm{Im}\{" + Y_name + r"\}$ (S)")
    for ax in axs[:, 1]:
        ax.tick_params(axis="y", labelleft=True)
    for ax in axs[-1, :]:
        ax.set_xlabel("Frequency (Hz)")
    for ax in axs.flat:
        ax.margins(x=0)
    return axs


def plot_passivity_index(res: OutputAdmittance, ax: Axes | None = None) -> Axes:
    """
    Plot the input feedforward passivity index of the output admittance matrix.

    Parameters
    ----------
    res : OutputAdmittance
        Output admittance.
    ax : ~matplotlib.axes.Axes, optional
        Axes to plot on. If not given, a new figure is created.

    Returns
    -------
    ~matplotlib.axes.Axes
        Axes of the plot.

    """
    if ax is None:
        set_style(plt.rcParams["text.usetex"])  # Keeps the choice of the LaTeX style
        _, ax = plt.subplots()
    Y_c = np.array([[res.Y_dd, res.Y_qd], [res.Y_dq, res.Y_qq]])
    Y_c = np.moveaxis(Y_c, -1, 0)
    nu_F = 0.5 * np.min(np.linalg.eigvalsh(Y_c + np.matrix_transpose(Y_c.conj())), 1)
    ax.axhline(0, linestyle="--", color="k", linewidth=1)
    ax.semilogx(res.f_e, nu_F)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Passivity index (S)")
    ax.margins(x=0)
    return ax


def plot_operating_point(
    res: OutputAdmittance, base: utils.BaseValues, ax: Axes | None = None
) -> Axes:
    """
    Plot the voltage and current vectors of the operating point.

    The converter voltage, the PCC voltage, the grid voltage, and the grid current are
    plotted.

    Parameters
    ----------
    res : OutputAdmittance
        Output admittance with the operating point.
    base : ~motulator.grid.utils.BaseValues
        Base values for per-unit conversion.
    ax : ~matplotlib.axes.Axes, optional
        Axes to plot on. If not given, a new figure is created.

    Returns
    -------
    ~matplotlib.axes.Axes
        Axes of the plot.

    """
    if ax is None:
        set_style(plt.rcParams["text.usetex"])  # Keeps the choice of the LaTeX style
        _, ax = plt.subplots()
    ax.grid(True, zorder=0)
    ax.add_patch(Circle((0, 0), 1, fill=False, edgecolor="gray", zorder=1))
    vectors = [
        (res.e_g0 / base.u, "blue", r"$\mathbf{e}_\mathrm{g0}$"),
        (res.u_g0 / base.u, "red", r"$\mathbf{u}_\mathrm{g0}$"),
        (res.u_c0 / base.u, "black", r"$\mathbf{u}_\mathrm{c0}$"),
        (res.i_g0 / base.i, "green", r"$\mathbf{i}_\mathrm{g0}$"),
    ]
    scale = {"angles": "xy", "scale_units": "xy", "scale": 1}
    for x, color, label in vectors:
        ax.quiver(0, 0, x.real, x.imag, color=color, label=label, zorder=2, **scale)
    ticks = [-1, -0.5, 0, 0.5, 1]
    ax.set(xlabel="d (p.u.)", ylabel="q (p.u.)", xticks=ticks, yticks=ticks)
    ax.set(xlim=(-1.2, 1.2), ylim=(-1.2, 1.2), aspect="equal")
    ax.legend(loc="upper left")
    return ax
