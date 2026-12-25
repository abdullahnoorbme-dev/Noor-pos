NOOR POS — AUTOMATIC DESKTOP UPDATE
===================================

This package keeps the desktop shortcut connected to the application files
inside THIS folder. A background watcher checks the app folder every 2 seconds.

WHAT IT AUTOMATICALLY DETECTS
- New, replaced, edited or deleted Python (.py) files
- HTML templates
- CSS and JavaScript
- JSON and text configuration files
- Common image and icon assets

WHEN A CODE FILE CHANGES
The local NOOR POS server restarts automatically. The desktop window keeps
the same address (http://127.0.0.1:5001). Refresh the NOOR POS window after
the restart to see the changed page.

HOW TO USE
1. Extract the complete package to a permanent folder.
2. Run SETUP_NOOR_POS.bat once.
3. Run CREATE_DESKTOP_SHORTCUT.bat once.
4. Open NOOR POS using its desktop shortcut.
5. Put updated application files into the correct locations INSIDE:
   NOOR_POS_FULL_MIGRATION_BASE\noor_pos
6. Wait a few seconds, then refresh the NOOR POS window.

IMPORTANT LIMITS
- This does not merge a random ZIP or arbitrary files into the software.
  New files must be the app's actual update files and placed in their correct
  folders. A new Python module must also be imported/used by the app.
- The watcher ignores the data folder so customer, stock and sales database
  files do not trigger restarts or get overwritten.
- The desktop shortcut points to this exact folder. Keep this folder in place.
- This is a local browser app window, not a compiled native EXE.
- The watcher runs in the background until STOP_NOOR_POS_SERVER.bat is used
  or Windows is shut down.
- If the server fails after an update, check data\desktop-server-error.log
  and data\auto-update.log.


AUTOMATIC LAN SERVER START
--------------------------
The NOOR POS desktop shortcut now starts BOTH:
1. The local server for this computer at http://127.0.0.1:5001
2. The LAN server listening on the computer's network interfaces at port 5001.

Other computers/phones/tablets on the same Wi-Fi/LAN can connect using:
http://YOUR-COMPUTER-IP:5001

To find the correct IP address:
- Run SHOW_NOOR_POS_LAN_ADDRESS.bat inside this folder.
- Use the displayed http://...:5001 address on other devices.

WINDOWS FIREWALL
- If other devices cannot connect, run ALLOW_NOOR_POS_LAN.bat once.
- Approve the Windows administrator prompt.
- The rule is limited to Private network profiles and TCP port 5001.
- Keep the PC awake and connected to the same network while others use POS.

SECURITY NOTE
- LAN access makes the application reachable by devices on your local network.
  Use only a trusted private Wi-Fi/LAN, keep NOOR POS user passwords enabled,
  and do not expose port 5001 to the public internet.
