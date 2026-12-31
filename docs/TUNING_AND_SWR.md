# Field tuning and SWR

[Help home](README.md)

The assistant never presses PTT, keys CW or starts RF transmission. These operations prepare or observe the radio; the operator controls any transmission. Connect a suitable antenna or dummy load before keying.

## Start field tuning

This feature currently requires the verified native FTX-1 profile, receive state, split off and MAIN selected for transmit.

1. Say **start field tuning** (or start tuning).
2. Listen to the proposed temporary setup and click to confirm.
3. The assistant saves the original frequency, mode and power, selects CW upper and the project's conservative minimum of 5 W, and moves 5 kHz away. From USB it moves down; from LSB it moves up. Other modes use the implemented mode-specific offset; listen to the announced target. If that shift would leave the US amateur band, it moves the other way; if neither direction stays inside the band, it refuses and changes nothing. It does not check your license class limits within a band.
4. After verified setup it announces the result. Check that the temporary frequency is clear before manually keying and operating your external tuner. A 5 kHz offset does not ensure a clear channel. This is not automatic internal-ATU operation.
5. Release your key. Say **finish tuning** (or finish field tuning), then click to restore the saved frequency, mode and power.

Example: 14.250 MHz USB at 6 W becomes 14.245 MHz CW at 5 W, then finish tuning restores all three original values.

The saved session survives an assistant restart. If restoration fails, retain the saved state and retry finish tuning after recovering the connection. Do not change the amplifier/power arrangement or delete recovery files during a session. Ordinary setting changes and assistant updates are blocked until tuning is finished.

## Read SWR

Say **read SWR**, **check SWR**, or **SWR**. Follow the spoken instructions. With an appropriate RF load connected, key the radio yourself when asked, then release it. The assistant samples while RF is present and reports an estimated SWR from the radio meter. It cannot obtain a current SWR from receive-only operation and it does not transmit to obtain a reading.

This is the radio/Hamlib meter estimate, not a calibrated external instrument. Current live support is the verified FTX-1 profile; other radios may not provide this feature. If you do not key, it times out without a reading.
