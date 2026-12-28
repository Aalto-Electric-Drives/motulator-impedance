# motulator-impedance

**Mechanical impedance of machine drives and output admittance of grid converters for [*motulator*](https://github.com/Aalto-Electric-Drives/motulator)**

[![PyPI version](https://img.shields.io/pypi/v/motulator-impedance.svg)](https://pypi.org/project/motulator-impedance/)

Documentation: https://aalto-electric-drives.github.io/motulator-impedance/

This package measures small-signal frequency responses of systems built in *motulator* by frequency sweeps: the system is simulated to its operating point, a small-signal excitation is injected one frequency at a time, and the response is computed with the discrete Fourier transform. The frequencies are simulated in parallel. Two responses are provided:

- **Mechanical impedance** <i>Z</i><sub>M</sub>(<i>s</i>) = −Δ<i>τ</i><sub>M</sub>(<i>s</i>)/Δ<i>ω</i><sub>M</sub>(<i>s</i>) of a machine drive, which describes the dynamics of the machine and its control system as seen from the shaft [[1]](#references). The rotor speed is imposed, and speed excitations are superimposed on it. A drive whose mechanical impedance is passive (its phase within ±90°) is stable with any passive mechanical system.
- **Output admittance** of a grid converter at the point of common coupling (PCC) [[2]](#references), as a 2×2 matrix in synchronous coordinates. The PCC voltage is imposed by a stiff source, and voltage excitations are injected in the d- and q-axes. The admittance is the basis of impedance-based stability analysis, e.g., through its passivity index.

## Installation

Install the package from PyPI in a [virtual environment](https://packaging.python.org/en/latest/guides/installing-using-pip-and-virtual-environments/) (*motulator* is installed as a dependency). On Linux and macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install motulator-impedance
```

On Windows, the environment is created and activated with `py -m venv .venv` and `.venv\Scripts\activate`.

For development, clone the repository and install the package with `pip install -e ".[dev]"`.

## Usage

The system model and the control system are built as in [*motulator*](https://aalto-electric-drives.github.io/motulator/usage.html). The mechanical impedance of a drive, whose rotor speed is imposed by `ExternalRotorSpeed`:

```python
import matplotlib.pyplot as plt
import motulator.drive.control.im as control
import numpy as np
from motulator.drive import model

from motulator_impedance import drive

par = model.InductionMachineInvGammaPars(
    n_p=2, R_s=60e-3, R_R=30e-3, L_sgm=2.2e-3, L_M=24.5e-3
)
mechanics = model.ExternalRotorSpeed(40.0)  # Operating-point speed (rad/s)
mdl = model.Drive(
    model.InductionMachine(par), mechanics, model.VoltageSourceConverter(u_dc=540)
)
reference_gen = control.FluxReferenceGenerator(par, psi_s_nom=1.04, i_s_max=170.0)
vhz_ctrl = control.ObserverBasedVHzController(par, reference_gen)
ctrl = control.VHzControlSystem(vhz_ctrl)
ctrl.set_speed_ref(40.0)

if __name__ == "__main__":  # Needed for the parallel processes, see Scope
    freqs = np.geomspace(1, 500, 50)
    res = drive.measure_mechanical_impedance(mdl, ctrl, abs_w_e=0.3, freqs=freqs)
    drive.plot_mechanical_impedance(res)
    plt.show()
```

The output admittance of a grid converter:

```python
import matplotlib.pyplot as plt
import numpy as np
from motulator.grid import control, model

from motulator_impedance import grid

mdl = model.GridConverterSystem(
    model.VoltageSourceConverter(u_dc=650),
    model.LFilter(L_f=5e-3),
    model.ThreePhaseSource(w_g=2 * np.pi * 50, e_g=326.6),
)
inner_ctrl = control.CurrentVectorController(
    control.CurrentReferenceGenerator(i_max=30.0),
    control.CurrentController(L=5e-3),
    T_s=1 / 10e3,
)
ctrl = control.GridConverterControlSystem(inner_ctrl)
ctrl.set_power_ref(5e3)
ctrl.set_reactive_power_ref(0.0)

if __name__ == "__main__":
    freqs = np.geomspace(1, 10e3, 100)
    res = grid.measure_output_admittance(mdl, ctrl, abs_u_e=3.0, freqs=freqs)
    grid.plot_output_admittance(res)
    grid.plot_passivity_index(res)
    plt.show()
```

The results are dataclasses, which can be saved, e.g., by `scipy.io.savemat(path, dataclasses.asdict(res))`. Complete examples are in the [example gallery](https://aalto-electric-drives.github.io/motulator-impedance/examples/index.html).

## Scope

- The frequencies are simulated in parallel processes by default (`multiprocess=True`), so the model and the control system must be picklable: use module-level functions or callable objects as references, not lambda functions. In a script, call the measurement under `if __name__ == "__main__":`, since the processes import the script again on Windows and macOS, as well as on Linux from Python 3.14 onward. In the interactive interpreter, use `multiprocess=False`.
- Near half the sampling frequency, the response of the sampled control system has two components at almost the same frequency. Use more excitation periods, e.g., `n_periods_excitation=40`, to separate them in the measurement of the output admittance.
- The grid impedance of the system model affects only the operating point, since the admittance is measured with the PCC voltage imposed. The DC bus is included in the measurement.

## References

1. Hartikainen, Tiitinen, Laine, Hinkkanen, "Identification of mechanical impedance of an electric machine drive for drivetrain design," Proc. IEEE IEMDC, 2023, https://doi.org/10.1109/IEMDC55163.2023.10238992
1. Määttä, Kukkola, Seppänen, Hinkkanen, "Open-source Python tool for grid converter output admittance identification," 2026, https://arxiv.org/abs/2607.10653

## Contributors

<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->

<!-- prettier-ignore-start -->

<!-- markdownlint-disable -->

<table>
  <tbody>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/maattaj11"><img src="https://avatars.githubusercontent.com/u/165767331?v=4?s=50" width="50px;" alt="Juho Määttä"/><br /><sub><b>Juho Määttä</b></sub></a><br /><a href="https://github.com/Aalto-Electric-Drives/motulator-impedance/commits?author=maattaj11" title="Code">💻</a> <a href="#example-maattaj11" title="Examples">💡</a> <a href="#ideas-maattaj11" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/HannuHar"><img src="https://avatars.githubusercontent.com/u/96597650?v=4?s=50" width="50px;" alt="Hannu Hartikainen"/><br /><sub><b>Hannu Hartikainen</b></sub></a><br /><a href="https://github.com/Aalto-Electric-Drives/motulator-impedance/commits?author=HannuHar" title="Code">💻</a> <a href="#ideas-HannuHar" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/lauritapio"><img src="https://avatars.githubusercontent.com/u/85596019?v=4?s=50" width="50px;" alt="Lauri Tiitinen"/><br /><sub><b>Lauri Tiitinen</b></sub></a><br /><a href="https://github.com/Aalto-Electric-Drives/motulator-impedance/commits?author=lauritapio" title="Code">💻</a> <a href="#ideas-lauritapio" title="Ideas, Planning, & Feedback">🤔</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://research.aalto.fi/en/persons/marko-hinkkanen"><img src="https://avatars.githubusercontent.com/u/76600872?v=4?s=50" width="50px;" alt="Marko Hinkkanen"/><br /><sub><b>Marko Hinkkanen</b></sub></a><br /><a href="https://github.com/Aalto-Electric-Drives/motulator-impedance/commits?author=mhinkkan" title="Code">💻</a> <a href="#ideas-mhinkkan" title="Ideas, Planning, & Feedback">🤔</a> <a href="#example-mhinkkan" title="Examples">💡</a> <a href="#mentoring-mhinkkan" title="Mentoring">🧑‍🏫</a></td>
    </tr>
  </tbody>
</table>

<!-- markdownlint-restore -->

<!-- prettier-ignore-end -->

<!-- ALL-CONTRIBUTORS-LIST:END -->
