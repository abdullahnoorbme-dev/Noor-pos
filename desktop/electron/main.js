const { app, BrowserWindow, dialog, Menu, ipcMain } = require("electron");
const { spawn } = require("node:child_process");
const { randomUUID } = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");

const port = "5001";
const url = `http://127.0.0.1:${port}`;
const instanceToken = randomUUID();
let server;

function serverExecutable() {
  if (process.env.NOOR_SERVER_EXECUTABLE) {
    return process.env.NOOR_SERVER_EXECUTABLE;
  }
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "server", "noor_server.exe");
  }
  return path.join(__dirname, "..", "build", "noor_server", "noor_server.exe");
}

function waitForServer(timeoutMs = 60000) {
  const started = Date.now();
  return new Promise((resolve, reject) => {
    const check = () => {
      if (server && server.exitCode !== null) {
        reject(new Error("NOOR POS server exited during startup. Check server.log in its data folder."));
        return;
      }
      const request = http.get(`${url}/internal/health`, (response) => {
        response.resume();
        if (response.statusCode === 204 &&
            response.headers["x-noor-instance"] === instanceToken) resolve();
        else retry();
      });
      request.setTimeout(1500, () => request.destroy());
      request.on("error", retry);

      function retry() {
        if (Date.now() - started >= timeoutMs) {
          reject(new Error("NOOR POS server did not start. See the app log in its data folder."));
        } else {
          setTimeout(check, 500);
        }
      }
    };
    check();
  });
}

function startServer() {
  const executable = serverExecutable();
  if (!fs.existsSync(executable)) {
    throw new Error(`Bundled NOOR POS server was not found: ${executable}`);
  }

  const dataDir = path.join(app.getPath("userData"), "data");
  fs.mkdirSync(dataDir, { recursive: true });
  const logFd = fs.openSync(path.join(dataDir, "server.log"), "a");
  const serverDir = path.dirname(executable);
  const tesseractDir = path.join(serverDir, "tesseract");
  const env = {
    ...process.env,
    NOOR_DATA: dataDir,
    NOOR_INSTANCE_TOKEN: instanceToken,
    NOOR_HOST: process.env.NOOR_ALLOW_LAN === "1" ? "0.0.0.0" : "127.0.0.1",
    NOOR_PORT: port,
    NOOR_VERSION: publicVersionForDisplay(app.getVersion())
  };
  const tesseract = path.join(tesseractDir, "tesseract.exe");
  if (fs.existsSync(tesseract)) {
    env.NOOR_TESSERACT_CMD = tesseract;
    env.TESSDATA_PREFIX = path.join(tesseractDir, "tessdata");
    env.PATH = `${tesseractDir}${path.delimiter}${env.PATH || ""}`;
  }

  try {
    server = spawn(executable, [], {
      cwd: serverDir,
      env,
      windowsHide: true,
      stdio: ["ignore", logFd, logFd]
    });
  } finally {
    fs.closeSync(logFd);
  }
  server.once("error", (error) => {
    if (!app.isQuitting) {
      app.isQuitting = true;
      dialog.showErrorBox("NOOR POS could not start", error.message);
      app.quit();
    }
  });
  server.once("exit", (code) => {
    if (!app.isQuitting && code !== 0) {
      app.isQuitting = true;
      dialog.showErrorBox(
        "NOOR POS stopped",
        `The local server stopped (exit code ${code}). Check server.log in the NOOR POS data folder.`
      );
      app.quit();
    }
  });
}


async function getLatestRelease() {
  const response = await fetch("https://api.github.com/repos/abdullahnoorbme-dev/Noor-pos/releases/latest", {
    headers: { "Accept": "application/vnd.github+json", "User-Agent": "NOOR-POS-Updater" },
    signal: AbortSignal.timeout(15000)
  });
  if (!response.ok) throw new Error("GitHub update service returned HTTP " + response.status);
  return response.json();
}

function publicVersionForDisplay(internalVersion) {
  const value = String(internalVersion);
  const legacy = value.match(/^2\.0\.(\d+)$/);
  if (legacy) return "1." + String(Number(legacy[1])).padStart(2, "0");
  if (value === "2.1.0") return "2.01";
  return value;
}

function releaseVersionForComparison(tag) {
  // Legacy public 1.xx labels map to 2.0.x. Current release 2.01 maps to internal 2.1.0.
  const value = String(tag);
  if (value === "2.01") return "2.1.0";
  const legacy = value.match(/^1\.(\d{2})$/);
  return legacy ? "2.0." + Number(legacy[1]) : value;
}

function isNewerVersion(latest, current) {
  // Compare both values in the same internal version scheme.
  // Public release 1.04 maps to app version 2.0.4; do not compare 1.09 to 2.0.4 directly.
  const normalizedLatest = releaseVersionForComparison(latest);
  const normalizedCurrent = releaseVersionForComparison(current);
  const parse = value => String(value).split(/[.-]/).map(part => Number.parseInt(part, 10) || 0);
  const a = parse(normalizedCurrent), b = parse(normalizedLatest);
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if ((b[i] || 0) > (a[i] || 0)) return true;
    if ((b[i] || 0) < (a[i] || 0)) return false;
  }
  return false;
}

async function downloadAndInstallUpdate(release) {
  const asset = (release.assets || []).find(item =>
    /^NOOR_POS_Windows_Setup\.exe$/i.test(item.name)
  );
  if (!asset || !asset.browser_download_url) {
    throw new Error("The latest release does not contain NOOR_POS_Windows_Setup.exe.");
  }
  const tempInstaller = path.join(app.getPath("temp"), "NOOR_POS_Update_Setup.exe");
  const response = await fetch(asset.browser_download_url, {
    headers: { "User-Agent": "NOOR-POS-Updater" },
    signal: AbortSignal.timeout(120000)
  });
  if (!response.ok || !response.body) throw new Error("Could not download the installer (HTTP " + response.status + ").");
  const installerBytes = Buffer.from(await response.arrayBuffer());
  fs.writeFileSync(tempInstaller, installerBytes);
  if (asset.digest && asset.digest.startsWith("sha256:")) {
    const actual = require("node:crypto").createHash("sha256").update(fs.readFileSync(tempInstaller)).digest("hex");
    if (actual.toLowerCase() !== asset.digest.slice(7).toLowerCase()) {
      fs.rmSync(tempInstaller, { force: true });
      throw new Error("Installer integrity check failed. The downloaded file was deleted.");
    }
  }
  // Launch the normal visible installer only after the user has explicitly chosen
  // to update. Never use NSIS silent mode for a startup-triggered update.
  const installer = spawn(tempInstaller, [], { detached: true, stdio: "ignore", windowsHide: false });
  installer.unref();
  app.isQuitting = true;
  app.quit();
}

async function checkForUpdates(manual = false) {
  try {
    if (manual) await dialog.showMessageBox({ type: "info", title: "NOOR POS updater", message: "Checking for the latest release..." });
    const release = await getLatestRelease();
    const latest = String(release.tag_name || "").replace(/^v/i, "");
    const current = app.getVersion();
    if (!latest) throw new Error("The release version is missing.");
    if (isNewerVersion(latest, current)) {
      // Startup checks and manual checks must both require user consent before
      // downloading/running an installer or requesting Windows administrator access.
      const choice = await dialog.showMessageBox({
        type: "info", title: "NOOR POS update available",
        message: "NOOR POS " + latest + " is available. You are using " + publicVersionForDisplay(current) + ".",
        detail: "Download and verify the official Windows installer. It will open visibly so you can review and confirm installation. Noor POS will close only after you choose to update.",
        buttons: ["Download update", "Later"], defaultId: 0, cancelId: 1
      });
      if (choice.response === 0) {
        await downloadAndInstallUpdate(release);
        return { status: "installing", latest, current };
      }
      return { status: "later", latest, current };
    } else if (manual) {
      await dialog.showMessageBox({ type: "info", title: "NOOR POS is up to date", message: "Installed version " + publicVersionForDisplay(current) + " is the latest published release." });
    }
  } catch (error) {
    if (manual) await dialog.showMessageBox({ type: "error", title: "Update failed", message: error.message });
  }
}

ipcMain.handle("noor:check-for-updates", async () => {
  return await checkForUpdates(true);
});

function installAppMenu() {
  const menu = Menu.buildFromTemplate([
    { label: "NOOR POS", submenu: [
      { label: "Update Now", click: () => checkForUpdates(true) },
      { type: "separator" },
      { label: "Exit", click: () => app.quit() }
    ] }
  ]);
  Menu.setApplicationMenu(menu);
}

async function openApp() {
  const window = new BrowserWindow({
    width: 1280,
    height: 850,
    minWidth: 900,
    minHeight: 650,
    autoHideMenuBar: false,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      preload: path.join(__dirname, "preload.js"),
      sandbox: true
    }
  });

  await waitForServer();
  await window.loadURL(url);
}

app.whenReady().then(async () => {
  try {
    startServer();
    await openApp();
    // Check shortly after startup, but never install automatically. The update
    // dialog offers Update Now or Later and leaves the app/data untouched on Later.
    setTimeout(() => checkForUpdates(false), 2500);
  } catch (error) {
    if (!app.isQuitting) {
      dialog.showErrorBox("NOOR POS startup error", error.message);
    }
    app.quit();
  }
});

app.on("before-quit", () => {
  app.isQuitting = true;
  if (server && !server.killed) server.kill();
});

app.on("window-all-closed", () => app.quit());
