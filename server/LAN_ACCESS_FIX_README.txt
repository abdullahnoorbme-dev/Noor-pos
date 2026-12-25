NOOR POS LAN ACCESS FIX

1. On the MAIN Windows PC, start NOOR POS using its desktop shortcut. Keep it running.
2. Open SHOW_NOOR_POS_LAN_ADDRESS.bat. It prints the correct phone/tablet URL and checks whether port 5001 is listening on 0.0.0.0.
3. If it says no server, restart using the desktop shortcut. If needed, run START_NOOR_POS_LAN.bat.
4. If it says LAN LISTENING YES but the phone cannot connect, right-click ALLOW_NOOR_POS_LAN.bat and choose Run as administrator.
5. Connect phone/tablet to the same non-guest Wi-Fi. Open the exact http://LAN-IP:5001 address shown. Do not use 127.0.0.1 on another device.

The firewall rule is limited to LocalSubnet traffic. Keep the main PC awake and connected. Do not expose port 5001 to the public internet.
