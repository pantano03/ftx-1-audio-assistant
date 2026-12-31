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
| `signal report` | Signal report reads the strength of the station being received, such as five nine. |
| `zero in` | Zero in corrects tuning by ear. On sideband and A M it moves to the nearest whole kilohertz. On C W the radio tunes to the signal being received. |
| `update assistant` | Update, or update assistant, checks for assistant updates. |
| `shutdown` | Shutdown, or power off, shuts down the assistant. |
| `disable confirmations` | Disable confirmations makes radio changes without asking. Enable confirmations asks again. |
| `repeat` | Repeat reads a pending proposal again. |
| `cancel` | Cancel cancels a pending proposal. |

## Additional accepted phrases

Read commands also accept current frequency, read the frequency, tell me the frequency, what is the frequency, what is my frequency, and the corresponding phrases for mode or power. Help also accepts help me, list all commands, available commands and what commands can I use. Frequency and power changes accept set or change, optionally with the word the. Numbers such as one hundred watts and one forty six point five two are accepted. Mode selection accepts set, change, select or switch mode to, optionally with the word the before mode. Use an exact mode name or abbreviation; ambiguous sideband alone asks which sideband.

## Mode choices

upper sideband, lower sideband, C W upper, C W lower, F M, A M, data upper sideband, data lower sideband, narrow F M, narrow A M, data F M, narrow data F M, C four F M digital narrow, C four F M voice wide. Supported choices and setting limits depend on the connected radio. USB/LSB and acronym aliases are accepted.

## Signal report

Say **signal report** while the other station is transmitting. The assistant watches the main receiver's S-meter for about two seconds after it recognizes the command, takes the strongest reading, and answers like **“Received five nine.”** If the meter shows nothing, it says “No signal on the meter.”

Only the second number is measured. A radio cannot measure readability, so the first number is always five; lower it yourself if the station is hard to copy. Anything above S9 is reported as five nine. The meter also shows noise and interference, so a noisy band gives a reading even with no station present. The scale comes from Hamlib's FTX-1 table and is approximate. This command requires the verified FTX-1 profile.

## Zero in

Tune by ear, then say **zero in**.

**Sideband and AM:** the assistant moves to the nearest whole kilohertz, so 14.239.3 becomes 14.239. It does not listen to the station; it assumes the station is on a whole kilohertz, as most voice stations are. It will be wrong if the station is between kilohertz, or if you were tuned more than half a kilohertz off. Listen to the frequency it announces, and if the voice sounds worse, say the frequency you want. Exactly halfway, such as 14.239.5, it changes nothing and asks you to say the frequency. It also changes nothing between 5.330 and 5.407 MHz, because 60 meter channels are often set to a half kilohertz.

**CW:** the assistant uses the FTX-1's own automatic zero-in, which tunes to the signal actually being received. Get close by ear first, and use it while the station is sending. If the frequency did not move, it says so. This requires the verified FTX-1 profile and works on the main receiver.

Other modes are left alone. Zero in changes the radio, so it asks for a click unless confirmations are disabled. If the receive clarifier is on, turn it off first; it shifts what you hear away from the frequency shown.

## Confirming or cancelling

A quick wheel click confirms a proposed setting, tuning operation, shutdown or update. Saying “confirm” never authorizes a change. Say “cancel” or remain silent to cancel. Say “repeat” to hear a pending proposal again and continue waiting for a click. Asking for help or giving an unrecognized command clears that proposal. Turn the wheel for speaker volume.

## Turning confirmations off

Say **disable confirmations** and changes to frequency, mode and power, zero in, and starting or finishing field tuning, are made as soon as they are recognized. The assistant still checks the radio afterwards and says what it set, so listen to the reply: a misheard number is applied, not proposed. Shutdown, assistant updates and choosing a radio model always need a click. Say **enable confirmations** to be asked again. **Turn confirmations off** and **turn confirmations on** also work. The choice is remembered across restarts, and the assistant says “Confirmations are disabled” when it starts that way. Confirmations are on until you disable them.

If automatic identification asks for a radio model, say its manufacturer and model and click to confirm. Help remains available during identification. Frequency-only speech is accepted, with megahertz assumed; explicit kilohertz and hertz are also accepted.

The assistant does not key the transmitter. SWR sampling requires manual keying with an antenna or dummy load connected.

Version 1.0.1 also accepts the single word **update**. On version 1.0.0, use **update assistant** to obtain this release.

Version 1.0.2 pre-generates the next short help sentences during continuous playback to avoid synthesis gaps. Confirmation requests end with the rising spoken question “Is that correct?”; verified readbacks remain statements. Wheel confirmation and help cancellation are unchanged.
