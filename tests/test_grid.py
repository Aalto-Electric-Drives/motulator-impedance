"""Tests of the output admittance measurement."""

from collections.abc import Callable

import numpy as np
import pytest
from motulator.common.model import Sensor, TwoLevelModulator
from motulator.grid import control, model

from motulator_impedance import grid
from motulator_impedance._sweep import dft

u_nom = np.sqrt(2 / 3) * 400  # Peak phase voltage
w_nom = 2 * np.pi * 50
Z_b = u_nom / (np.sqrt(2) * 10)
L_b = Z_b / w_nom


def grid_frequency(t: float) -> float:
    """Grid angular frequency (rad/s) stepping from 50 Hz to 60 Hz at 50 ms."""
    return 1.2 * w_nom if t > 0.05 else w_nom


def system(
    u_dc: float | None = 650,
    w_g: float | Callable[[float], float] = w_nom,
    modulator: TwoLevelModulator | None = None,
    sensors: model.GridConverterSensors | None = None,
) -> model.GridConverterSystem:
    """Grid converter system, fed by a DC bus if `u_dc` is None."""
    converter = model.VoltageSourceConverter(u_dc=u_dc, modulator=modulator)
    dc_bus = None if u_dc else model.DCBus(C_dc=1e-3, u_dc=650)
    return model.GridConverterSystem(
        converter,
        model.LFilter(L_f=0.2 * L_b),
        model.ThreePhaseSource(w_g=w_g, e_g=u_nom),
        dc_bus=dc_bus,
        sensors=sensors,
    )


def test_dft_of_unevenly_sampled_signal() -> None:
    """The DFT finds a sinusoid sampled at uneven instants."""
    t = np.sort(np.random.default_rng(0).uniform(0, 0.1, 4000))
    u = 2.0 * np.cos(2 * np.pi * 50 * t + 0.3)
    for window in (False, True):
        y = dft(t, u, 50.0, 3, window)
        assert y == pytest.approx(np.exp(0.3j), rel=1e-3)
    with pytest.raises(ValueError, match="three periods"):
        dft(t, u, 50.0, 2, window=True)


def gfl_ctrl(L: float, T_s: float) -> control.CurrentVectorController:
    """Grid-following controller."""
    reference_gen = control.CurrentReferenceGenerator(i_max=30)
    return control.CurrentVectorController(
        reference_gen, control.CurrentController(L), T_s=T_s
    )


@pytest.mark.parametrize("dc_bus", [False, True])
def test_admittance_at_sampling_frequency(dc_bus: bool) -> None:
    """
    The measured GFL admittance at the sampling frequency and at its multiple is that
    of the filter.
    """
    # At the sampling frequency and its multiples, the excitation aliases to zero
    # frequency in the sampled control system, so the converter voltage does not
    # respond to it. The results at the multiple need more evaluation points than the
    # default per sampling period.
    T_s, L_f = 1e-4, 0.2 * L_b
    if dc_bus:
        mdl = system(u_dc=None)
        assert mdl.dc_bus is not None
        mdl.dc_bus.set_external_dc_current(10.0)
        dc_bus_ctrl = control.DCBusVoltageController(
            C_dc=1e-3, alpha_dc=2 * np.pi * 30, p_max=10e3
        )
        ctrl = control.GridConverterControlSystem(gfl_ctrl(L_f, T_s), dc_bus_ctrl)
        ctrl.set_dc_bus_voltage_ref(650.0)
    else:
        mdl = system()
        ctrl = control.GridConverterControlSystem(gfl_ctrl(L_f, T_s))
        ctrl.set_power_ref(5e3)
    ctrl.set_reactive_power_ref(0.0)
    freqs = np.array([1 / T_s, 5 / T_s])
    res = grid.measure_output_admittance(
        mdl, ctrl, 0.05 * u_nom, freqs, t0=0.1, t1=0.02, multiprocess=False
    )

    Y_c = np.array([[res.Y_dd, res.Y_qd], [res.Y_dq, res.Y_qq]])
    for k, w_e in enumerate(2 * np.pi * freqs):
        Z_L = L_f * np.array([[1j * w_e, -w_nom], [w_nom, 1j * w_e]])
        assert np.allclose(Y_c[..., k], np.linalg.inv(Z_L), atol=0.01 / (w_e * L_f))
    freqs *= 2  # The results have their own frequency array
    assert res.f_e[0] == pytest.approx(1 / T_s)


def test_operating_point_at_changed_grid_frequency() -> None:
    """The operating point is computed at the grid frequency reached at `t0`."""
    T_s, L_f = 1e-4, 0.2 * L_b
    mdl = system(w_g=grid_frequency)
    ctrl = control.GridConverterControlSystem(gfl_ctrl(L_f, T_s))
    ctrl.set_power_ref(5e3)
    ctrl.set_reactive_power_ref(0.0)
    res = grid.measure_output_admittance(
        mdl, ctrl, 0.05 * u_nom, np.array([1 / T_s]), t0=0.2, multiprocess=False
    )
    assert abs(res.u_g0) == pytest.approx(u_nom, rel=0.01)
    assert res.Y_dd[0] == pytest.approx(1 / (2j * np.pi * res.f_e[0] * L_f), rel=0.05)


def test_measurement_model_keeps_modulator_and_sensors() -> None:
    """The measurement model has the modulator and the sensors of the system."""
    sensors = model.GridConverterSensors(i_c=Sensor(alpha=2 * np.pi * 1e3))
    mdl = system(modulator=model.CarrierComparison(single_update=True), sensors=sensors)
    ctrl = control.GridConverterControlSystem(gfl_ctrl(0.2 * L_b, T_s=1e-4))
    ctrl.set_power_ref(5e3)
    ctrl.set_reactive_power_ref(0.0)
    mdl_inj, *_ = grid._operating_point(mdl, ctrl, t0=0.02, N_eval=10, n_periods=1)
    modulator = mdl_inj.converter.modulator
    assert isinstance(modulator, model.CarrierComparison) and modulator.single_update
    assert modulator is not mdl.converter.modulator  # Each converter has its own
    assert mdl_inj.sensors.i_c.alpha == sensors.i_c.alpha


def test_parallel_sweep_equals_serial() -> None:
    """The frequencies simulated in parallel processes give the serial results."""
    mdl = system()
    ctrl = control.GridConverterControlSystem(gfl_ctrl(0.2 * L_b, T_s=1e-4))
    ctrl.set_power_ref(5e3)
    ctrl.set_reactive_power_ref(0.0)
    serial, parallel = (
        grid.measure_output_admittance(
            mdl,
            ctrl,
            0.05 * u_nom,
            np.array([500.0, 2e3]),
            t0=0.1,
            t1=0.02,
            multiprocess=multiprocess,
        )
        for multiprocess in (False, True)
    )
    for Y in ("Y_dd", "Y_qd", "Y_dq", "Y_qq"):
        np.testing.assert_allclose(getattr(parallel, Y), getattr(serial, Y), rtol=1e-9)
