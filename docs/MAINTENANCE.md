# Updates and maintenance for operators

[Help home](README.md)

## Update the assistant

1. Connect Ethernet or configure [Wi-Fi](WIFI.md), with internet access.
2. Keep the P10S connected and finish any field-tuning session.
3. Click, wait for the tone, and say **update assistant**, **update**, or **check for assistant updates**.
4. If it is current, it says so. If a verified update is available, listen to the installation question and briefly click to approve. Say cancel or remain silent to decline.
5. Keep power connected while it installs and restarts the assistant. Listen for completion. Failed startup restores the previous application automatically. A missing speakerphone can leave the final startup check waiting; reconnect it.

Version 1.0.0 requires update assistant; the single word update is supported from 1.0.1 onward. Normal updates preserve saved volume, radio profiles, Wi-Fi settings, models and recovery state. The device verifies signed downloads; no GitHub account is needed on the assistant.

## Scheduled maintenance

Provisioned units check Linux packages daily around 03:00 and assistant releases around 03:30, with a small scheduling variation. Linux package installation is scheduled for Sunday around 04:00 while idle. Times use the configured device timezone, currently America/Los_Angeles on the provisioned units. Missed persistent jobs can run after the next startup.

Assistant application releases are not installed automatically: approve one by voice request and wheel confirmation. Linux maintenance does not reboot automatically. A required reboot is deferred; use shutdown and restart at a convenient time. If you click the wheel while maintenance has the assistant, it says so; try again later.

Application releases do not flash the radio, upgrade its firmware, provision an OS image, or replace the tested speech models and native runtime. Publisher and recovery details are in [signed application updates](UPDATES.md).
