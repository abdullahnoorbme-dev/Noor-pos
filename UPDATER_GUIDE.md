# NOOR POS update system

## Update checks

- Windows Electron app checks the GitHub Releases API shortly after startup. If a newer semantic version tag is published, it offers to open the official release page. The user must close NOOR POS and run the Windows installer; the updater does not silently replace a running app.
- Android has an **Updates** toolbar button. It checks the latest GitHub release and opens the release page when a newer tag is available. The user downloads the APK and confirms installation through Android's package installer.
- Update checks are optional and never block normal/offline startup.

## Publishing an update

1. Build the Windows installer and Android APK using the repository's GitHub Actions workflows.
2. Test both builds and back up business data before rollout.
3. Create a GitHub Release with a semantic version tag newer than the installed app, e.g. `v2.1.0`.
4. Attach the Windows installer and Android APK to the release.
5. Use clear asset names such as `NOOR_POS_Windows_Setup.exe` and `NOOR_POS_Android.apk`.

## Android signing requirement

Android only accepts an in-place app update when the new APK is signed with the same signing certificate as the installed app. The current workflow builds a debug APK; GitHub-hosted runners may generate different debug signing keys on different runs. Therefore, the current update checker is release discovery only and a released APK may require uninstall/reinstall unless a persistent signing key is configured. Uninstalling can delete Android-local POS data, so export a backup first.

For production updates, configure a stable private release keystore using GitHub Actions secrets, build signed release APKs, and securely preserve the keystore for every future version. Never commit the keystore or passwords to this repository.
