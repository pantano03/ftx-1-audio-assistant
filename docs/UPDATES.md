# Signed application updates

[Help home](README.md) · [Wi-Fi setup](WIFI.md) · [FTX-1 settings](FTX1_SETUP.md)

This is an application release channel for a provisioned Orange Pi 5 Max running the tested Jammy, Hamlib, Piper, Silero and RKNN runtime. It does not provision a fresh OS, change radio firmware, replace speech models or install arbitrary Python packages.

## Operator commands

Click the P10S wheel and say **update assistant** or **check for assistant updates**. An available, verified release asks whether to install it, ending with **“Is that correct?”** A quick wheel press confirms. Spoken cancellation or silence cancels. Updates do not transmit or key the radio. Finish an active field-tuning session before updating.

A daily check runs silently around 03:30 America/Los_Angeles. It never installs an application release automatically. The explicit voice command checks again. Linux packages are checked daily around 03:00 and installed weekly Sunday 04:00 while idle; those jobs do not reboot automatically.

## Release trust and recovery

The device pins an Ed25519 public key in root-owned `/etc/ftx-assistant-updates/`. The matching private key stays in a mode-0700 publisher directory on the development unit, with the key mode 0600. GitHub downloads need no account token on either assistant. Manifest and payload signatures/hashes, paths, platform and runtime compatibility are verified before an install is offered, and again before files are changed.

The independent unprivileged worker saves previous files and an fsync-backed transaction journal before replacing application files. It starts the new service and checks the version, Silero and P10S controls. Failed startup restores the previous application; interrupted copying rolls back at the next worker run. A missing speakerphone leaves verification pending until it is connected. Volume, radio profiles, Wi-Fi credentials, tuning/recovery state, models and the Python environment are outside the application payload.

## Provisioned-device bootstrap

These steps require the existing `/home/orangepi/ftx-assistant` runtime; they are not an SD-card installer. On development, create the publisher directory and Ed25519 key once with OpenSSL 3. Keep a secure offline backup of that private key before retiring or replacing the development unit. Never upload it or copy it onto a recipient device.

Copy `publishing/build_release.py` into the development publisher directory, and install the public key plus worker using:

```sh
sudo bash scripts/install_updater.sh "$PWD" /path/to/publisher-public.pem
```

Only that public key goes onto recipient devices. The helper/trust bootstrap is administrator-managed; normal application releases cannot overwrite it. OS maintenance can be installed with `sudo bash scripts/install_maintenance.sh "$PWD"` after validating the board and idle behavior.

## Publish a release

Validate the application on development, including real P10S startup. The builder additionally runs the application tests and ten exact-frequency/mode fixtures through RKNN with CPU fallback forbidden. Model and native runtime hashes must match recipients. On the authorized Mac with GitHub CLI access, run:

```sh
python3 publishing/publish_release.py --dev orangepi@DEVELOPMENT_HOST --version 1.0.1 --notes-file release-notes.txt
```

The publisher builds/signs on development, verifies the downloaded artifacts, commits their application source to this repository, and creates the versioned GitHub release. Only the manifest, signature and application tarball are uploaded. Choose a new version for every release; do not replace a published release. The publisher stops if `main` has application changes that the development unit lacks; copy them to the unit first, or pass `--overwrite-main` to replace them deliberately. The private signing key stays on development, and the GitHub account credential stays on the Mac.

`updater/test_core.py` exercises real signatures, corrupt archives, interrupted installs and rollback. The first release was additionally tested using the real worker and a deliberately broken local package, which was never published. Hardware-free CI can be run with `python scripts/run_ci_tests.py`. GitHub Actions runs it on every push and pull request.
