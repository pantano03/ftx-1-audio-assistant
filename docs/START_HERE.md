# Connect and start

[Help home](README.md)

## What you need

Use the supplied, provisioned assistant, its suitable regulated power supply, the P10S USB speakerphone, and a known-good USB data cable for the radio. The tested radio connection is USB-A at the Orange Pi host port to USB-C at the FTX-1 side connector. The assistant and radio each have their own power supply. Do not expect the radio USB cable to power the assistant.

## First setup

1. With the assistant off, connect the P10S to an Orange Pi USB-A port. Connect the radio USB data cable to another USB-A port.
2. Check the [FTX-1 CAT settings](FTX1_SETUP.md). Turn the radio on.
3. For networking, connect Ethernet to your router, or follow [Wi-Fi setup](WIFI.md). Network access is optional for ordinary radio use.
4. Apply assistant power. Wait for its spoken ready message and radio connection announcement. A radio connected later is also detected.
5. Briefly click and release the P10S wheel. Wait for the tone, say **status**, then stop speaking. After about 1.5 seconds without speech it finishes recording and reads frequency, mode and power.
6. Turn the wheel to adjust the assistant speaker. It announces volume up or down. The saved volume is used at the next startup, including startup announcements.

The assistant microphone is the P10S, not the radio microphone. Its spoken replies come from the P10S; the radio still handles received signals. A missing speakerphone can leave startup waiting silently until it is connected.

## Try a setting

Click, wait for the tone, then say **set frequency to fourteen point two five zero**. Listen to the proposed value. Briefly click the wheel to approve it. Say **cancel**, or remain silent, to reject it. After applying a setting, the assistant checks the radio and reads back the result.

Start with **status** and read commands if you only want to explore. Say **help** for the complete spoken guide; click the wheel during help to stop it and hear **Help cancelled**.

## Stop safely

Say **shutdown**, then click to confirm. Wait for the shutdown announcement and allow about 20 to 30 seconds for Linux to halt before disconnecting power. Board LEDs may be disabled, so they are not a reliable shutdown indicator. Reapply power to start again.
