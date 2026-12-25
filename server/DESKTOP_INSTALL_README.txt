NOOR POS — DESKTOP SHORTCUT FIX
================================

WHY THE OLD SHORTCUT DID NOT CHANGE
The desktop shortcut was still pointing to the folder from which it was
originally created. Extracting a newer ZIP into another folder does not
automatically update an existing Windows shortcut. Also, the previous
launcher reused any app already running on port 5000, which could show the
older version.

INSTALL THIS COMBINED PACKAGE
1. Extract the complete NOOR_POS_FULL_MIGRATION_BASE folder to a permanent
   location, for example C:\NOOR_POS_UPDATED.
2. Open NOOR_POS_FULL_MIGRATION_BASE\noor_pos.
3. Run SETUP_NOOR_POS.bat once.
4. Run CREATE_DESKTOP_SHORTCUT.bat once. This overwrites the desktop shortcut
   named "NOOR POS" so it points to THIS folder.
5. Double-click the NOOR POS desktop icon.

IMPORTANT
- This desktop shortcut starts the updated app on 127.0.0.1:5001 so it does
  not accidentally open an older server running on port 5000.
- The desktop shortcut is local to this PC. For other devices on the same
  Wi-Fi/LAN, use run_lan.bat as before.
- Existing data folder is preserved; do not delete it.
- If the desktop shortcut still opens an old window, close that window and
  double-click the shortcut again after running CREATE_DESKTOP_SHORTCUT.bat.
- This is a browser app-style window, not a compiled native EXE.


LAUNCHER NOTE
The desktop shortcut now launches through NOOR_POS_Launcher.vbs to keep the PowerShell window hidden and handle folder paths with spaces.
