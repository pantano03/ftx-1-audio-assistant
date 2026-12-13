# Yaesu FTX-1 connection settings

[Help home](Home)

## USB CAT baseline

The following radio facts come from Yaesu's [FTX-1 CAT reference, English 2508-C](https://github.com/pantano03/ftx-1-audio-assistant/blob/main/docs/https://www.yaesu.com/Files/4CB893D7-1018-01AF-FA97E9E9AD48B50C/FTX-1_CAT_OM_ENG_2508-C.pdf). The project baseline is 38,400 baud, 8 data bits, no parity and one stop bit.

Connect the side USB-C data port to an assistant USB-A host port. The radio exposes Enhanced COM (CAT-1) and Standard COM (CAT-2). The assistant selects Enhanced CAT-1 and excludes the Standard interface.

Open **OPERATION SETTING > GENERAL** on the radio:

- **CAT-1 RATE: 38400 bps**.
- **CAT-1 CAT-3 STOP BIT: 1bit**.
- **CAT-1 TIME OUT TIMER: 10ms** is Yaesu's factory baseline; retain a working setting rather than changing it just for this guide.

Yaesu specifies MAIN firmware 1.08 or later for CAT. Check by holding FUNC, then choosing **EXTENSION SETTING > SOFT VERSION**. Preserve a known-working radio/tuner firmware combination; assistant updates do not update radio firmware. Discuss compatibility before upgrading a radio whose tuner depends on an earlier release.

## Separate transmit-control settings

Yaesu's [later CAT reference, Japanese 2512-D, connection pages](https://github.com/pantano03/ftx-1-audio-assistant/blob/main/docs/https://connect.yaesu.com/indivisual/wp-content/uploads/2025/11/FTX-1_CAT_OM_JPN_2512-D.pdf) distinguishes CAT from RTS/DTR transmit control. For a dedicated assistant-only setup, **RPTT SELECT OFF** and **PC KEYING OFF** prevent unused serial transmit-control functions. RPTT settings are mode-specific, with separate preset settings; CW has its own keying setting. Do not overwrite an intentional FT8/PTT configuration without reviewing it.

USB CAT does not require changing **TUN/LIN PORT SELECT** to CAT-3. CAT-3 uses the separate TUNER/LINEAR connector and conflicts with using that connector for a tuner or amplifier. Keep the accessory setting appropriate to your actual equipment.

## Assistant-specific behavior

The provisioned Linux image already supplies the CP210x driver. Windows COM numbers and Windows driver installation steps are not needed on the assistant. The serial connection uses no hardware flow control, with RTS and DTR inactive. There is no need to copy a CAT RTS menu setting from a different Yaesu model.

FT8 modulation-source and USB audio gain settings do not configure the P10S. Leave those settings alone when adding the assistant for CAT control.

Turn the radio on before starting the assistant for the simplest connection sequence. If identification fails, verify this page, the USB data cable and exclusive use of the serial port. Say **status** after connection to check fresh values. The current native FTX-1 implementation controls the MAIN side.

## Power levels

Read power reports the configured CAT power, not measured RF output. The radio's power source and attached hardware constrain available power. The project uses a conservative 5 W floor for field tuning; it does not infer amplifier output from a spoken wattage. The Optima/SPA-1 PC2 path is implemented and tested in software, but has not been bench-verified with that amplifier. Do not assume all power configurations have been physically tested.
