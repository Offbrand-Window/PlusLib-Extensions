# PROS installation and link smoke test

Use the official PROS CLI, V5 ARM toolchain on PATH, actual template ZIPs and an existing copy of the published PlusLib ZIP. The script creates a temporary home, template registry and project for each supplied kernel. It installs both extensions, verifies every installed file byte-for-byte, links synthetic fixture code, optionally installs PlusLib and links again, then removes each extension and verifies the remaining package(s) are unchanged.

The official PROS 4.2.1 kernel uses GNU++23 (Arm GNU 13.3.Rel1); 4.2.2 uses GNU++26 (Arm GNU 15.2.Rel1). Run each kernel with its matching toolchain. The supported kernel range is recorded in both template manifests.

From the Extensions repository:

```sh
python3 scripts/build_templates.py
python3 tests/install-smoke/run.py \
  --kernel-zip "/path/to/kernel@4.2.1.zip" \
  --auto-grab "dist/PlusLibExtAutoGrab@0.1.0.zip" \
  --lift "dist/PlusLibExtLiftCalibration@0.1.0.zip" \
  --core "/path/to/PlusLib@0.2.1.zip"
```

To test 4.2.2, repeat with its kernel ZIP and matching compiler. Omit `--core` to test only an ordinary V5 project without PlusLib. Set `--pros` to the absolute CLI path if needed. If installing CLI 3.5.6 from PyPI in a fresh virtual environment, its older API dependencies require `sentry-sdk<2` and `setuptools<81`.

This verifies installability and compile/link behavior, not physical mechanical travel, sensor accuracy, or autonomous competition suitability. The fixture does not command a robot and should **not** be uploaded.
