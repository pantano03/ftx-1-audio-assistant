# Other radios and identification

[Help home](README.md)

The FTX-1 is the verified hardware baseline. Hamlib provides a broad model catalogue, but a listing does not guarantee automatic identification or complete functionality in this assistant.

On connection, the assistant first verifies a remembered profile. Eligible known USB interfaces receive bounded read-only identification probes. It does not indiscriminately send every manufacturer's command to every serial device. If a usable connection cannot identify the exact model, it may announce Radio connected. If identification needs help, say the manufacturer and full model when asked and click to confirm the proposed selection.

Frequency, mode, power, receiver-volume suppression and meter capabilities vary by radio. Field tuning and SWR currently require the verified FTX-1 implementation. Unsupported capabilities should report an explanation rather than silently substitute an unrelated control.

When changing radios, leave the assistant running and connect the new radio with its correct CAT data interface. Connection monitoring runs while idle and normally notices changes within a few seconds; retries and identification can take longer. If identification asks for a model, speak it clearly. Use status to verify readback before trying a setting.

Keep a record of model, firmware, cable/interface and the commands tested when reporting compatibility. Do not assume an RS-232 or TTL connector can plug directly into USB without its proper interface.
