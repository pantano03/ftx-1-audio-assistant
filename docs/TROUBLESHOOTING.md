# Troubleshooting and support

[Help home](README.md)

## No ready message or sound

Check assistant power and the P10S USB connection. Turn the wheel up a little. Saved volume applies at startup. Startup may wait for a missing speakerphone. The assistant speaker is separate from the radio speaker. Give Linux time to start before clicking.

## No recording tone

Wait until ordinary playback finishes, then briefly click and release the wheel. Do not hold it. If a proposal is pending, the click confirms it instead of starting another recording. During help, it cancels help. If still silent, reconnect the speakerphone and contact support.

## Command not understood

Wait for the tone, speak clearly and pause. Use individual digits after point, such as fourteen point zero seven four. Use a mode from the command list. Move the microphone away from wind and loud received audio. Help lists the valid commands and can be interrupted by a click.

## Radio missing or repeated disconnect announcements

Confirm radio power, a USB data cable, and the FTX-1 CAT settings. Reseat the connectors and check whether movement causes a disconnect. Avoid running another program on the same CAT port. A USB link can fail independently of speech software. Persistent failures need inspection of power, USB logs, cable and temperatures; do not assume software or heat is the only cause.

If a radio was already connected at boot but was missed, try disconnecting and reconnecting its USB cable with the radio on. Ask status after reconnection. A repeatedly dropping link should be corrected before setting or restoring tuning parameters.

## Wi-Fi or updates fail

Follow [Wi-Fi setup](WIFI.md), including the open FTX Assistant Setup network and http://192.168.4.1. Internet is required for an update check. Ethernet to your router is the recovery option. The USB port is not a computer network connection. Say update assistant again when internet access returns. Keep the P10S connected throughout installation so the update can finish its startup check.

## Setting rejected

Listen to the explanation. Power and modes depend on the connected radio, current power source and attached equipment. If you changed a knob after hearing a proposal, give a new command. To end an interrupted tuning session, recover the radio connection and use finish tuning; do not delete the saved session.

## Information for support

Describe the exact spoken command, response, radio model and firmware, power arrangement and whether the problem follows a connector movement or reboot. Do not post Wi-Fi passwords or private device configuration in a public GitHub issue.

For an administrator with the supplied login, these read-only checks help. Replace ASSISTANT_IP with the address shown by your router:

```sh
ssh orangepi@ASSISTANT_IP
systemctl --user status ftx-assistant.service --no-pager
curl -s http://127.0.0.1:8080/status
journalctl --user -u ftx-assistant.service -b -n 80 --no-pager
lsusb
ls -l /dev/serial/by-id/
systemctl list-timers 'ftx-system*' --all
systemctl --user list-timers 'ftx-assistant*' --all
sudo nvme smart-log /dev/nvme0
```

NVMe SMART temperature and CPU thermal zones describe different components. Compare temperatures with the limits for the installed hardware. Keep ventilation clear. Avoid touching or removing storage while powered.

The local diagnostic page is http://ASSISTANT_IP:8080 on the same network. Its Listen action uses the assistant microphone, not your browser microphone. It is a local support tool, not a cloud service, and displayed values may be from the last query. Use spoken status for fresh radio values.
