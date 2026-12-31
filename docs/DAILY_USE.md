# Everyday operation

[Help home](README.md)

## The wheel

- **Turn:** change assistant volume and hear volume up or volume down. Volume is remembered across restarts.
- **Brief click while idle:** begin a command. Wait for the tone, then speak. Do not hold the button.
- **Brief click while a proposal is waiting:** confirm that exact proposal.
- **Brief click during help:** stop help and hear Help cancelled.

Long-press behavior is not dependable on this speakerphone. During an ordinary reply, wait for it to finish before starting the next command.

## Recording and confirmation

Recording ends after about 1.5 seconds without detected human speech. Wind filtering and voice detection help, but strong noise can still affect recognition. Speak toward the microphone, shield it from direct wind, and use a normal clear voice. If no speech begins, listening times out.

Read commands require no confirmation. Changes to frequency, mode and power, field-tuning actions, application installation and shutdown need a physical wheel click after the proposal. Listen carefully before clicking. Spoken confirm does not approve a change. Say cancel or remain silent to reject it. Repeat reads a pending proposal again. Asking for help or giving an unrecognized command clears the proposal.

To skip the click for frequency, mode, power and field-tuning changes, say **disable confirmations**. Say **enable confirmations** to bring it back. Shutdown and updates always need a click.

The assistant checks that radio state still matches the proposal before writing, then verifies the result. If you turn a radio knob while a proposal is pending, it may reject the change; give the command again.

## Frequency examples

Say **set frequency to fourteen point two five zero**, or simply **fourteen point two five zero**, for 14.250 MHz. Use individual digits after point. **Seven point one seven five** means 7.175 MHz. Explicit kilohertz or hertz are also accepted. The frequency determines the band; there is no need to say set twenty meters. Frequency changes do not automatically choose a mode.

## Readback and radio audio

**Status** fetches frequency, mode and power together. Use read frequency, read mode or read power for one item. After manually turning radio knobs, ask again: the current version does not continuously announce every manual change.

On supported radios, receiver AF gain is temporarily reduced during recording and assistant speech, then restored. The FTX-1 uses AF-gain control rather than MU1/MU0. The radio's own audio-volume knob and the assistant wheel control different speakers. Audio suppression depends on radio capabilities.

## Help

Say **help**, **list commands**, or **what can I say**. Unknown commands also start the full guide; malformed known commands may instead request a correction. Click the wheel to interrupt help. The [command reference](COMMANDS.md) lists every supported command family and selectable mode.
