# NOOR POS

NOOR POS is a full pharmacy POS, inventory, clinical and administration system. The Windows installer bundles the application, Python runtime, Python packages, and OCR engine; a separate Python installation is not needed.

## Install

1. Download `NOOR_POS_Windows_Setup.exe` from the repository's [Releases](https://github.com/abdullahnoorbme-dev/Noor-pos/releases).
2. Run the installer and launch **NOOR POS** from the desktop shortcut.
3. On first start, create the pharmacy administrator account.

The Windows app keeps its database and backups in its application data folder. Uninstalling NOOR POS does not remove that data folder. Back it up regularly.

## Android

The Android APK is a native installable client and needs no Python installation on the phone. To share the same records, the Windows PC must be running NOOR POS and the phone must be on the same trusted Wi-Fi:

1. In NOOR POS on Windows, open **Tools → Mobile Access** and note the PC's address. If Windows Firewall prompts the first time, allow access on private networks.
2. Install `NOOR_POS_Android.apk` from Releases.
3. Open it and enter the PC address with port `5001`, for example `http://192.168.1.20:5001`.

The Android app is a client, not a second database server. The Windows computer must remain on while Android is in use, so both devices see the same business data. Do not expose the server directly to the public internet.

## Building

The Windows installer is built by `.github/workflows/build-windows-app.yml`; the Android APK is built by `.github/workflows/build-android.yml`. Both can be started manually from the repository's **Actions** tab.
