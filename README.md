# PlusLib Extensions

See the [dedicated documentation site](https://offbrand-window.github.io/PlusLib-Extensions/) for installation, CLI and API guides.

An optional extension marketplace for VEX V5 robots using [PlusLib](https://github.com/Offbrand-Window/PlusLib) and PROS. Install only the helpers your robot needs. Extensions have independent versions and installation packages; they do not replace PlusLib or change its motion functions, odometry, PID controllers, or existing project configuration.

## Extensions

| Extension | Marketplace ID | What it does |
| --- | --- | --- |
| AutoGrab | `auto-grab` | Detects an object from consecutive distance readings, with separate detection and rearm thresholds. |
| LiftCalibration | `lift-calibration` | Converts a measured distance into a height estimate using two calibrated endpoints. |

These are general-purpose helpers. Neither extension commands a motor, runs an autonomous mechanism routine, or creates a sensor polling task.

## Requirements

- A VEX V5 PROS 4.2.1 or 4.2.2 project.
- PlusLib 0.2.1 installed (the marketplace currently pins this supported version) in that project when using the marketplace CLI. Follow [PlusLib's installation guide](https://offbrand-window.github.io/PlusLib/download.html) if necessary.
- Python 3.9 or later for the marketplace CLI, and the native PROS CLI on your PATH for installation or removal. The marketplace has no third-party Python runtime dependencies.

## Marketplace CLI

Install the verified [marketplace wheel](https://github.com/Offbrand-Window/PlusLib-Extensions/releases/download/v0.1.0/pluslib_extensions_cli-0.1.0-py3-none-any.whl) in an isolated Python environment (no Git checkout required):

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "https://github.com/Offbrand-Window/PlusLib-Extensions/releases/download/v0.1.0/pluslib_extensions_cli-0.1.0-py3-none-any.whl"
```

Alternatively, clone or download this repository and run the following from its root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

On Windows, activate with `.venv\Scripts\activate` (Command Prompt) or `.venv\Scripts\Activate.ps1` (PowerShell) instead of the `source` command.

In your robot project's PROS terminal, with the Python environment active, discover or inspect extensions:

```sh
pluslib-extensions list
pluslib-extensions info auto-grab
```

Install only the extensions you want:

```sh
pluslib-extensions install auto-grab
pluslib-extensions install lift-calibration
```

List just the extensions installed in your project:

```sh
pluslib-extensions installed
```

The marketplace finds your project's `project.pros` file if you run from the project directory or one of its subdirectories. You can also specify a project explicitly on `list`, `installed`, `install`, or `remove`:

```sh
pluslib-extensions install auto-grab --project "/path/to/robot/project"
```

The marketplace verifies the downloaded package checksum and uses native PROS template installation. Each extension has its own template and version.

If you prefer not to install the command, run the module directly from the marketplace repository root:

```sh
python3 -m pluslib_extensions_cli list
python3 -m pluslib_extensions_cli install auto-grab --project "/path/to/robot/project"
```

Remove an extension by removing its includes and calls from your code, then running:

```sh
pluslib-extensions remove auto-grab
```

Use `remove lift-calibration` for the other extension. This removes only the selected extension. Keep PlusLib installed if your code uses its chassis functions. Rebuild after adding or removing an extension:

```sh
pros make clean
pros make
```

## Manual PROS template installation

The extensions are independent header-only PROS templates. To install without the marketplace CLI, use the matching release's packaged PROS template ZIP, not a GitHub source archive:

- AutoGrab: `PlusLibExtAutoGrab@0.1.0.zip`
- LiftCalibration: `PlusLibExtLiftCalibration@0.1.0.zip`

For AutoGrab, in your robot project:

```sh
pros c fetch "/path/to/PlusLibExtAutoGrab@0.1.0.zip"
pros c apply PlusLibExtAutoGrab@0.1.0 --no-download --no-upgrade
pros make
```

For LiftCalibration, substitute the corresponding package:

```sh
pros c fetch "/path/to/PlusLibExtLiftCalibration@0.1.0.zip"
pros c apply PlusLibExtLiftCalibration@0.1.0 --no-download --no-upgrade
pros make
```

The direct templates have no runtime dependence on PlusLib's chassis or controllers. You can use these headers in a supported PROS project that has no PlusLib installation. Remove a manual installation with `pros c uninstall PlusLibExtAutoGrab@0.1.0 --no-remove-empty-dirs` or `pros c uninstall PlusLibExtLiftCalibration@0.1.0 --no-remove-empty-dirs` after removing the associated source calls, then clean and rebuild.

## AutoGrab

Include this header only in the files where you use the detector:

```cpp
#include "pluslib_extensions/auto_grab.hpp"

pluslib_extensions::AutoGrab pickup(60, 100, 3);

bool updatePickupDetector(std::int32_t freshRangeMm) {
    // Call only on fresh sensor readings while detection is armed.
    return pickup.update(freshRangeMm);
}

void resetPickupAfterRelease() {
    // Call only after your own release routine has confirmed the area is clear.
    pickup.reset();
}
```

The parameters are near distance (60 mm), clear distance (100 mm), and required consecutive samples (3). Choose values for your actual sensor mounting and object.

- Three consecutive valid readings at or below 60 mm cause `update()` to return `true` once. Subsequent readings do not repeatedly trigger.
- Three consecutive valid readings at or above 100 mm rearm the detector. Readings between these thresholds do not trigger or rearm it.
- Invalid readings break the consecutive count, but do not rearm a latched detector. If the empty sensor normally sees no target, explicitly reset only after confirming the area is clear.
- Call once per fresh measurement. Reprocessing the same reading repeatedly does not establish that an object is stable.
- The near threshold must be at least 20 mm, clear must exceed near and be at most 2000 mm, and sample count must be positive. Invalid settings never trigger.

Use one detector per independently monitored sensor. Pass a reading from `pros::Distance::get()` into `updatePickupDetector()` only while detection is armed. The result is a one-time detection request, not a claw or motor command. Your own mechanism controller is responsible for deciding what to do, any travel limits, timeout, cancellation and disabled behavior.

## LiftCalibration

Measure the distance sensor reading at the bottom and top of a known linear travel. Enter those two readings in millimeters and the vertical travel in inches.

```cpp
#include "pluslib_extensions/lift_calibration.hpp"

// Example: 500 mm at the bottom, 100 mm at the top, 16 inches of travel.
const pluslib_extensions::LiftCalibration lift{500, 100, 16.0f};

std::optional<float> measuredLiftHeight(std::int32_t rawRangeMm) {
    return lift.height(rawRangeMm);
}
```

In this example, a 300 mm reading corresponds to 8 inches above the calibrated bottom. The raw distance may increase or decrease as the mechanism rises.

The conversion uses linear interpolation and returns an empty `std::optional` for an invalid reading, invalid calibration, or a reading outside the measured endpoints. It does not clamp bad readings to a valid-looking value. Check the optional before using the height. Do not continue a lift movement using missing or stale position feedback.

Check the two-point model at intermediate heights because it assumes the sensor distance changes linearly with height. This assumption may not be valid for a nonlinear or multi-stage mechanism.

Both extensions check that raw distance readings are within 20–2000 mm. A nearby unintended target may still produce a valid number. Consult the [V5 Distance Sensor specifications](https://kb.vex.com/hc/en-us/articles/360050696511-Using-the-Distance-Sensor-with-VEX-V5) and validate your own sensor placement.

## Use only what your robot needs

The extension templates add separate headers. They do not run any task just because they are installed or included. If you only need lift calibration, install only LiftCalibration. If you only need the detector, install only AutoGrab. Existing PlusLib projects do not need either one.

See [examples/auto_grab.cpp](examples/auto_grab.cpp) and [examples/lift_calibration.cpp](examples/lift_calibration.cpp) for minimal examples. The measurements here are placeholders, not hardware-validated recommendations. Test with your actual sensors and check applicable competition rules before using code in competition.

## Contributing

Keep extensions separate and optional. Use a unique package ID, PROS template name, and header under `pluslib_extensions/`. Add an independent version, document how users install and remove it, and include tests for normal, invalid, and unconfigured inputs. Do not overwrite PlusLib's files or make other extensions required by default. Update the marketplace catalog when adding or releasing a package. Preserve license notices and contributor credit.

## Attribution and license

Project credit: Bird’s Aren’t Real (RECF Team 3796B).

The AutoGrab and LiftCalibration helpers are adapted from [@SilentZ870's PlusLib contribution](https://github.com/Offbrand-Window/PlusLib/pull/1). The original MIT license and upstream attribution are preserved. See [LICENSE](LICENSE). Neither the extension marketplace nor its examples imply endorsement by RECF.
