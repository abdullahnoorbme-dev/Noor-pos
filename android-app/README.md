# NOOR POS Android app

This installable Android app contains its native WebView client and requires no
Python installation on the phone. It connects to the full NOOR POS server in
the self-contained Windows installer over the same trusted Wi-Fi/LAN. Business
records remain on the Windows PC so both devices see the same data.

## Install

1. Install NOOR POS on Windows using the release's `NOOR_POS_Windows_Setup.exe`.
2. On the Windows PC, start NOOR POS and open **Tools → Mobile Access** to
   see its LAN address. Allow NOOR POS through Windows Firewall for private
   networks if prompted.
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
