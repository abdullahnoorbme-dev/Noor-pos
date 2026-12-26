# NOOR POS

NOOR POS is a full pharmacy POS, inventory, clinical and administration system. The Windows installer bundles the application, Python runtime, Python packages, and OCR engine; a separate Python installation is not needed.

## Install

1. Download `NOOR_POS_Windows_Setup.exe` from the repository's [Releases](https://github.com/abdullahnoorbme-dev/Noor-pos/releases).
2. Run the installer and launch **NOOR POS** from the desktop shortcut.
3. On first start, create the pharmacy administrator account.

The Windows app keeps its database and backups in its application data folder. Uninstalling NOOR POS does not remove that data folder. Back it up regularly.

## Android

The Android APK is a standalone app: it includes the NOOR POS application and
runtime, and does not need a Windows PC, Python, or internet after installation.
On first launch, create the Admin account. Android stores its own separate
business database; it does not automatically sync with a Windows installation.
Use **Tools → Backup** to protect records. Uninstalling the Android app removes
its local data.

Direct Windows printer drivers and Tesseract-based scanned-document OCR are
platform-dependent and not included in the Android build.

## Building

The Windows installer is built by `.github/workflows/build-windows-app.yml`; the Android APK is built by `.github/workflows/build-android.yml`. Both can be started manually from the repository's **Actions** tab.

## Updates

NOOR POS includes GitHub Releases update checks on Windows and Android. See [UPDATER_GUIDE.md](UPDATER_GUIDE.md) for how update checks work, how to publish releases, and Android APK signing requirements.
