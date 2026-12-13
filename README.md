# FTX-1 Audio Assistant

**[User help and setup guide](docs/README.md)**

Offline speech control for an accessible amateur-radio companion, currently tested on an Orange Pi 5 Max with a P10S speakerphone and Yaesu FTX-1. Whisper uses the RK3588 NPU encoder; Piper provides spoken replies; Silero detects speech in background noise.

Click the speakerphone wheel, wait for the cue, speak, then pause. Turn the wheel for persistent volume control. Setting proposals require a wheel click; spoken cancellation or silence cancels them.

Say **help**, **list commands**, or **what can I say** for the complete spoken guide. Unrecognized commands also play it. Click the wheel while help is speaking to stop it and hear **“Help cancelled.”** See [all commands and mode choices](docs/COMMANDS.md).

Commands include `status`, `read frequency`, `read mode`, `read power`, `set frequency to fourteen point two five zero`, `set mode to upper sideband`, `set power to five watts`, `start field tuning`, `finish tuning`, `read SWR`, `update assistant`, and `shutdown`. The application does not key the transmitter. An SWR reading requires the operator to key manually with an appropriate RF load connected.

This repository contains application source and hardware-free tests. It excludes operating-system images, model weights, native runtime binaries, device profiles, credentials and signing private keys. A provisioned device supplies the runtime and model files described by `model-manifest.json`. Third-party model notices are in `licenses/`.

Signed application releases use a public verification key pinned on each provisioned device. Say **update assistant** to check; the installation question opens the normal wheel-confirmation flow. Failed startup rolls back automatically. See [release and maintenance instructions](docs/UPDATES.md). This repository supplies application updates for the tested runtime, not a fresh OS image.

Run hardware-free checks with Python 3.10+: `python -m pip install pyserial==3.5`, then `python scripts/run_ci_tests.py`. These tests substitute the voice model; they do not measure live microphone or NPU performance.
