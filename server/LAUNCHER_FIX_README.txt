NOOR POS DESKTOP LAUNCHER FIX
==============================

This update fixes the desktop shortcut entry point. It uses a small Windows
Script Host launcher so PowerShell starts hidden and paths containing spaces
are quoted correctly. The PowerShell launcher starts the watcher/server,
waits for http://127.0.0.1:5001, then opens Edge/Chrome in app mode.

INSTALL
1. Extract this ZIP into a permanent folder.
2. Keep your existing NOOR POS data folder. If replacing an existing folder,
   copy your old 'data' folder into the new noor_pos folder before first run.
3. Run SETUP_NOOR_POS.bat once.
4. Run CREATE_DESKTOP_SHORTCUT.bat once.
5. Double-click the NOOR POS desktop shortcut.

If it still fails, send these files from noor_pos\data:
- desktop-launcher.log
- auto-update.log
- desktop-server-error.log

The server listens on port 5001 on all interfaces for LAN access. For other
devices, use SHOW_NOOR_POS_LAN_ADDRESS.bat. If Windows Firewall blocks LAN,
run ALLOW_NOOR_POS_LAN.bat once on a trusted Private network.

This launcher has been repaired by static inspection of the uploaded ZIP.
It has not been executed on your Windows PC, so the logs are the next
diagnostic step if your machine has a different Python/browser setup.
