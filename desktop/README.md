# Windows packaged app

The Windows installer includes the complete NOOR POS Python server, all Python dependencies, the app templates and reference data, and Tesseract OCR. Users do not install Python, pip packages, or a separate OCR program.

The server runs on the PC at port 5001 and stores the database and backups under Electron's per-user application data folder. This allows the Android app to use the same database over the trusted local Wi-Fi network. Keep the PC on for Android access and do not expose port 5001 to the public internet.

The installer is built on a Windows GitHub Actions runner. Install Python 3.12 and Node.js 22 to build locally; then install `server/requirements.txt`, PyInstaller, and Tesseract OCR, run `pyinstaller --noconfirm --clean --distpath desktop/build packaging/noor_server.spec`, copy Tesseract OCR into `desktop/build/noor_server/tesseract`, run `npm ci` in this directory, and run `npm run dist:windows`.

Business records are separate from the installed program files and should be backed up before uninstalling or moving the app.
