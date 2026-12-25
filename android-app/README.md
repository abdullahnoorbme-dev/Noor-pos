# NOOR POS for Android

The Android APK includes the NOOR POS app source, Python runtime, web server and
its packages. Install and run it without a Windows PC, Python, or a network
connection. It creates a separate local database in Android app storage; it
does not sync with a Windows NOOR POS installation.

The first launch opens the Admin account setup screen. Create your pharmacy
account there. Back up the phone's business data regularly using NOOR POS's
backup feature. Uninstalling the app removes its local data.

## Platform-dependent features

The Android app includes the server-side POS, inventory, clinical records,
reports, and other application modules. Direct Windows printer drivers and
Tesseract-based scanned-document OCR are not available in the Android build.
Use Android's supported print/share choices where offered; scanner import can
still process supported document text when available.

## Build

The Android app is built by `.github/workflows/build-android.yml`. It bundles
the current `server/` source tree and Python packages into the APK. Download
the `noor-pos-android` artifact from a successful GitHub Actions run.
