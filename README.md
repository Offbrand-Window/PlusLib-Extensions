# PlusLib Marketplace · 0.4

Start with a **stock LemLib 0.5.6** VEX V5 project and enable only the pieces your robot uses. PlusLib 0.4 is a marketplace, not a second motion library installed alongside LemLib. The older PlusLib fork and marketplace 0.1 are separate versions.

[Documentation](https://offbrand-window.github.io/PlusLib-Extensions/) · [Migration guide](docs/migration.html) · [CLI reference](docs/cli.html) · [Releases](https://github.com/Offbrand-Window/PlusLib-Extensions/releases)

| Install ID | What you get |
| --- | --- |
| [`custom-motions`](docs/custom-motions.html) | Coordinate/pose paths, natural headings, waypoint overrides, heading lock, signed-distance drives and a FIFO motion queue. |
| [`gain-scheduling`](docs/gain-scheduling.html) | Optional setpoint- or error-based schedules in chassis and standalone PIDs; compatible C++ interface for PlusTune exports. |
| [`wall-localization`](docs/wall-localization.html) | Optional reset or EKF correction. Call `pluslib::setConfig(cfg)` once, then `pluslib::WallLocalization(true/false)`. |
| [`auto-grab`](docs/auto-grab.html) | A latched distance-sensor detection event; does not operate a claw. |
| [`lift-calibration`](docs/lift-calibration.html) | A linear height estimate from two measured range endpoints; does not command a motor. |

## Use it in a project

Back up your robot project. The v0.4 native features target an unmodified stock LemLib **0.5.6** installation on PROS **4.2.1 or 4.2.2**. Start from a successful baseline build. Do not install the legacy PlusLib compiled template with LemLib. See [installation](docs/install.html) for virtual-environment setup, Windows and manual helper instructions.

Download the complete **v0.4.0 wheel** from [Releases](https://github.com/Offbrand-Window/PlusLib-Extensions/releases) and install it into a Python environment with `python -m pip install "/path/to/pluslib_extensions_cli-0.4.0-py3-none-any.whl"`. The wheel includes pinned native build profiles. Installing from an arbitrary source checkout without the release payload is not equivalent. Then, in your robot project:

```sh
pluslib list
pluslib info wall-localization
pluslib install wall-localization --dry-run
pluslib install wall-localization
pluslib status
pros make clean
pros make
```

No native feature is selected by default. The marketplace uses a library built for the combination you selected, with the corresponding C++ headers; **do not mix and match headers and compiled archives**. The three native feature groups can be selected separately. AutoGrab and LiftCalibration are standalone header-only PROS templates; installing either does not activate a native feature or start hardware tasks. The marketplace does not rewrite your own robot code.

To remove a feature, first replace its calls and includes, then run `pluslib remove <id>` and clean-rebuild. Removing all native features restores stock LemLib, not the old PlusLib fork. PROS continues to list LemLib 0.5.6; use `pluslib status` to verify which native profile is actually installed. Do not manually update or overwrite installed LemLib files while native features are active. Read [migration and rollback](docs/migration.html) before converting an existing project.

## PlusTune

[PlusTune](https://github.com/Offbrand-Window/PlusTune) remains separate. Scheduled C++ exports use `pluslib/api.hpp` and require `gain-scheduling`. Fixed-only exports that use `lemlib/api.hpp` and `lemlib::` work on stock LemLib as-is. Older PlusTune v0.1.1 fixed exports use `pluslib` for both names: substitute the upstream spellings or keep the original snippet with the add-on installed. Test estimates on your actual robot; selecting an extension does not upload code or apply gains.

[Build from source and reproduce the release tests](BUILDING.md).

## History and contributions

[Legacy fork releases](https://github.com/Offbrand-Window/PlusLib/releases) · [Original marketplace 0.1 docs](docs/legacy-0.1/index.html) · [Contribution policy](docs/contribute.html)

Project credit: **Bird’s Aren’t Real (RECF Team 3796B)**. Based on [LemLib](https://github.com/LemLib/LemLib/tree/v0.5.6). The distance-sensor additions originate with [SilentZ870](https://github.com/Offbrand-Window/PlusLib/pull/1). Retain upstream copyright, license and third-party notices. This project is not an official release of LemLib, PROS, VEX or RECF.
