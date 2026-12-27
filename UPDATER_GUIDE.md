# NOOR POS updater

## Windows

The desktop app includes a **NOOR POS > Update Now** menu item and checks for updates shortly after startup. Both startup and manual checks show an **Update Now / Later** prompt; no installer is downloaded or launched unless the user chooses Update Now. The downloaded Windows installer is SHA-256 verified when GitHub supplies a digest, then launched visibly (not in silent mode) so the user can review it and approve the Windows administrator prompt if required. Noor POS exits only after the user chooses to install. Choosing Later leaves the current installation and data untouched. The installer must be attached to the release as `NOOR_POS_Windows_Setup.exe`. App data is kept in Electron's user-data directory, separate from install files. Keep regular backups.

## Android

Android's Updates toolbar button checks the latest release. Android permits apps to download a new APK, but installation must be confirmed by the user through the Android package installer; an app cannot silently self-install or bypass Android security. Keep APK signing consistent across versions to support in-place upgrades.

## Publishing

Build Windows and Android packages, test them, and attach the correct files to a GitHub Release with a newer semantic version tag. This source update bumps the Windows package version to 1.0.1. Do not publish a release until fresh build artifacts are ready and tested.
