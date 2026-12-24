# NOOR POS Android app

This Android app connects to a NOOR POS server running on a Windows PC on the
same trusted Wi-Fi/LAN. It is a client for the full NOOR POS system; business
data remains in the Windows installation.

## Install

1. Install NOOR POS on Windows using the release's `NOOR_POS_Windows_Setup.zip`.
2. On the Windows PC, start NOOR POS and run `SHOW_NOOR_POS_LAN_ADDRESS.bat`.
   If other devices cannot connect, run `ALLOW_NOOR_POS_LAN.bat` as Administrator.
3. Install `app-debug.apk` on the Android phone and allow installation from the
   browser or file manager when Android asks.
4. Connect the phone and PC to the same Wi-Fi, open NOOR POS, and enter the
   address displayed by the Windows LAN address script, including `:5001`.

Do not expose the NOOR POS server directly to the public internet.

## Build

The GitHub Actions workflow builds a debug APK whenever the Android project or
its workflow changes. Download `app-debug.apk` from the workflow run's
**Artifacts** section.

To build locally, use JDK 17, Android SDK Platform 35, Gradle 8.9, then run:

```sh
gradle -p android-app assembleDebug
```
