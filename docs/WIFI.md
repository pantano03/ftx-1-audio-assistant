# Wi-Fi and Ethernet setup

[Help home](README.md)

The provisioned assistant remembers Wi-Fi credentials. Ordinary speech and radio commands work without the internet; updates need internet access. These steps apply to supplied, provisioned devices. Installing the application repository alone does not install the operating system or Wi-Fi setup service.

## Ethernet option

Connect the assistant Ethernet port to your router before powering it on. Ethernet normally avoids the wireless setup process. Do not connect an Ethernet cable directly to a computer unless you have separately configured network sharing.

## Wi-Fi option: first network or a different location

1. Power on the assistant near your router or phone hotspot. If using a phone hotspot, enable it first and keep it available during setup.
2. The assistant first tries remembered networks. If none connects, allow about two minutes for **FTX Assistant Setup** to appear in your phone or computer's Wi-Fi list. A network still attempting to join can delay this fallback.
3. Join **FTX Assistant Setup**. It is an open setup network and has **no Wi-Fi password**. A notice that this network has no internet is expected; remain connected.
4. A connection page should open automatically. If it does not, open a browser and enter **http://192.168.4.1**. Use HTTP, not HTTPS. On a phone, temporarily disable automatic switching to cellular or another Wi-Fi network if it prevents reaching the page.
5. Select the destination Wi-Fi network and enter that network's password. This is your router or phone-hotspot password, not a password for FTX Assistant Setup. Submit the connection request and allow up to about two minutes.
6. The setup network disappears after a successful connection. Reconnect your phone or computer to the same home network or hotspot if needed. The assistant remembers the new connection for next time.

Keep the hotspot enabled when the assistant needs it. On an iPhone, Maximize Compatibility may help with a 2.4 GHz connection, but successful operation depends on the phone and wireless environment.

## If setup does not appear or does not connect

Move closer, check the destination password, and give the assistant time to finish joining. Check the exact name **FTX Assistant Setup**. If your computer prefers a working internet connection, explicitly stay on the setup network while entering the credentials. A VPN can prevent access to the local setup page.

For recovery, connect Ethernet from the assistant to your router and contact support. A USB cable between the assistant and a Mac is not a substitute for Ethernet: this image does not provide USB network sharing. Do not reimage the device or delete its saved state as an initial troubleshooting step.

The setup network is intended for nearby configuration. Avoid leaving an unconfigured assistant powered in a public place.
