# Rebuilding the 0.4.0 marketplace wheel

Users install the **complete release wheel**, not this source checkout. Building the wheel never requires a physical robot. Back up your own project and only run the matrix in disposable projects. No test uploads firmware.

## Inputs

- A clean [LemLib 0.5.6 source checkout](https://github.com/LemLib/LemLib/tree/v0.5.6), commit `3388145e0d90ee3c7c17d7267a30ef64367df4cb`.
- [Official stock LemLib@0.5.6.zip](https://github.com/LemLib/LemLib/releases/download/v0.5.6/LemLib%400.5.6.zip), hash `396923f36e8bd0ba2b29dda786c3987026c1927ecfbaf036f3b01ef3faa1f472`.
- Official [PROS V5 kernel 4.2.1](https://github.com/purduesigbots/pros/releases/tag/4.2.1) and [4.2.2](https://github.com/purduesigbots/pros/releases/tag/4.2.2) template ZIPs. Both checksums are pinned in the compositor. Use the compiled assets, not the source archive.
- Arm GNU Toolchain **14.3.Rel1 / GCC 14.3.1**, GNU Make, Git, Python 3.9+ and PROS CLI 3.5.6. Make `arm-none-eabi-g++`, `arm-none-eabi-ranlib`, `make`, `git` and `pros` available on PATH for release engineering. Host tests also require a C++23 compiler with ASan/UBSan. Do not substitute a generic ARM64 or host C++ compiler for the V5 target.
- For PlusTune parity, check out [PlusTune at ca2507a](https://github.com/Offbrand-Window/PlusTune/tree/ca2507aacc482d53c93567bc55346a2d5a19e672).

## Canonical release builder

Official v0.4.0 firmware payloads and the release wheel are generated on the repository's x86-64 Ubuntu 24.04 native-matrix CI, using the Arm GNU 14.3.Rel1 Linux distribution with verified archive SHA-256 `8f6903f8ceb084d9227b9ef991490413014d991874a1e34074443c2a72b14dbd`. Its stock and kernel ZIP hashes and upstream source commit are also locked. Different host toolchain distributions can produce distinct binary bytes even with the same target ABI and compiler version. Mac-built wheels are useful for isolated local QA but are not the canonical published binary or an interchangeable upgrade over an installed native profile.

The checked-in catalog now pins the firmware hashes produced by the original Linux native build (Actions run 52374193727, job 161997929862). All stock and header digests remain identical to the separately tested Mac build. A fresh Linux run must independently reproduce the complete checked-in catalog without any difference, then pass the installed-wheel native matrix for both kernels, PlusTune export linkage and interrupted-transaction recovery before the verified-wheel artifact is suitable for release. Do not bless a different digest or skip that comparison to make a release pass. Use the verified wheel and its SHA256SUMS.txt from the passing run.

If an early, locally built prerelease wheel installed native features, use that exact wheel to remove them all before replacing it with the canonical wheel. Preserve the project and hidden state, record the selected features, recover a pending transaction with the original CLI if necessary, remove the native features, confirm `pluslib status` reports stock, then reinstall the selected features with the verified published wheel and clean-rebuild. Recovery and manual library replacement are not substitutes for this migration.

## Build all 14 combinations

Start in a fresh marketplace checkout and use **absolute paths** in the variables below. Three native packages produce seven non-empty binary/header sets for each kernel. None are standalone additional drivetrain archives. The compositor builds each from the pinned original source in a fresh temporary directory; combined gain-scheduling uses the motion-aware patch only when custom motion is selected. The included integration tests cover the optional phases.

```sh
# Set UPSTREAM, STOCK_ZIP, KERNEL_ZIPS, and OUT to existing local inputs and scratch output.
for K in 4.2.1 4.2.2; do
  python3 scripts/build_native_profiles.py --upstream "$UPSTREAM" --stock "$STOCK_ZIP" \
    --kernel "$K" --kernel-zip "$KERNEL_ZIPS/kernel@$K.zip" --out "$OUT/profiles"
  python3 scripts/pack_native.py --kernel "$K" --stock "$STOCK_ZIP" \
    --profiles "$OUT/profiles/$K"
done
python3 -m venv "$OUT/build-venv"
"$OUT/build-venv/bin/python" -m pip install "setuptools==80.10.2" "wheel==0.48.0"
SOURCE_DATE_EPOCH=1735689600 "$OUT/build-venv/bin/python" -m pip wheel . \
  --no-deps --no-build-isolation --wheel-dir "$OUT/dist"
```

The JSON catalogs describe exact expected file hashes. The wheel embeds only one copy of each changed blob (including the necessary original file to restore stock). Binary blobs and build intermediates are **not committed**. A checkout with missing/wrong payloads will refuse to produce a wheel. Do not reuse a stale build directory for release. Compare the resulting JSON with the checked-in catalog and record the resulting wheel SHA. The release contains the LemLib and fmt licenses and attribution.

## Verification

```sh
python3 -m unittest discover -s tests -p 'test*.py' -v
python3 scripts/test_native_sources.py --upstream "$UPSTREAM" --plustune "$PLUSTUNE"
```

Create a temporary V5 project per kernel with PROS and apply the official stock LemLib 0.5.6 template. Install the built wheel in a separate venv. For each scratch project:

```sh
python3 scripts/matrix.py --base "$FRESH_STOCK_PROJECT" \
  --cli "$VENV/bin/pluslib" --sample tests/native/matrix_main.cpp --plustune-emitter tests/plustune/emit_consumer.py
```

The matrix copies the scratch project, installs/removes via the packaged entry point, clean-builds and links every active set, rejects a locally edited core header without mutation, and checks all non-build files against the original after the last uninstall. See [PlusTune fixtures](tests/plustune/README.md) for actual Swift and portable exporter outputs and parity checks. Use the existing independent PROS tests for header-only marketplace packages.

These are compile, software behavior, integrity and simulator checks. They do not certify field performance, Windows runtime behavior, or competition eligibility.
