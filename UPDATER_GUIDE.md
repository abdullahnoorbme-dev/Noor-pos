# NOOR POS updater

## Windows

The desktop app includes a **NOOR POS > Update Now** menu item. It checks the latest GitHub Release, downloads the Windows installer, verifies its SHA-256 digest when GitHub supplies one, asks for confirmation, then launches the installer silently and exits so the app can be replaced. The installer must be attached to the release as `NOOR_POS_Windows_Setup.exe`. App data is kept in Electron's user-data directory, separate from install files. Keep regular backups.

## Android

Android's Updates toolbar button checks the latest release. Android permits apps to download a new APK, but installation must be confirmed by the user through the Android package installer; an app cannot silently self-install or bypass Android security. Keep APK signing consistent across versions to support in-place upgrades.

## Publishing

Build Windows and Android packages, test them, and attach the correct files to a GitHub Release with a newer semantic version tag. This source update bumps the Windows package version to 1.0.1. Do not publish a release until fresh build artifacts are ready and tested.
