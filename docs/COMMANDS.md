# Voice commands

[Help home](README.md) · [Wi-Fi setup](WIFI.md) · [FTX-1 settings](FTX1_SETUP.md)

Click the wheel, wait for the tone, speak, and pause. Recording ends after 1.5 seconds without speech.

Say **help**, **list commands**, or **what can I say** to hear the complete guide. Unrecognized commands and unknown mode names read the same guide. While help is speaking, **click the wheel to stop it**; the assistant says **“Help cancelled.”**

| Command example | Meaning |
| --- | --- |
| `help` | Help lists the commands. |
| `status` | Status reads frequency, mode and power together. |
| `read frequency` | Read frequency. |
| `read mode` | Read mode. |
| `read power` | Read power. You can also just say frequency, mode or power. |
| `set frequency to fourteen point two five zero` | Set frequency to fourteen point two five zero. You can also say the frequency alone. Megahertz is assumed; kilohertz and hertz are also accepted. Use individual digits after point. |
| `set mode to upper sideband` | Set mode to upper sideband, or another supported mode. |
| `set power to five watts` | Set power to five watts, or another allowed whole number of watts. |
| `start field tuning` | Start field tuning, or start tuning, prepares low power C W tuning. |
| `finish tuning` | Finish tuning, or finish field tuning, restores frequency, mode and power. |
| `read swr` | Read S W R, or check S W R. This requires you to key manually with an antenna or dummy load connected. |
| `update assistant` | Update, or update assistant, checks for assistant updates. |
| `shutdown` | Shutdown, or power off, shuts down the assistant. |
| `repeat` | Repeat reads a pending proposal again. |
| `cancel` | Cancel cancels a pending proposal. |

## Additional accepted phrases

Read commands also accept current frequency, read the frequency, tell me the frequency, what is the frequency, what is my frequency, and the corresponding phrases for mode or power. Help also accepts help me, list all commands, available commands and what commands can I use. Frequency and power changes accept set or change, optionally with the word the. Numbers such as one hundred watts and one forty six point five two are accepted. Mode selection accepts set, change, select or switch mode to, optionally with the word the before mode. Use an exact mode name or abbreviation; ambiguous sideband alone asks which sideband.

## Mode choices

upper sideband, lower sideband, C W upper, C W lower, F M, A M, data upper sideband, data lower sideband, narrow F M, narrow A M, data F M, narrow data F M, C four F M digital narrow, C four F M voice wide. Supported choices and setting limits depend on the connected radio. USB/LSB and acronym aliases are accepted.

## Confirming or cancelling

A quick wheel click confirms a proposed setting, tuning operation, shutdown or update. Saying “confirm” never authorizes a change. Say “cancel” or remain silent to cancel. Say “repeat” to hear a pending proposal again and continue waiting for a click. Asking for help or giving an unrecognized command clears that proposal. Turn the wheel for speaker volume.

If automatic identification asks for a radio model, say its manufacturer and model and click to confirm. Help remains available during identification. Frequency-only speech is accepted, with megahertz assumed; explicit kilohertz and hertz are also accepted.

The assistant does not key the transmitter. SWR sampling requires manual keying with an antenna or dummy load connected.

Version 1.0.1 also accepts the single word **update**. On version 1.0.0, use **update assistant** to obtain this release.

Version 1.0.2 pre-generates the next short help sentences during continuous playback to avoid synthesis gaps. Confirmation requests end with the rising spoken question “Is that correct?”; verified readbacks remain statements. Wheel confirmation and help cancellation are unchanged.
