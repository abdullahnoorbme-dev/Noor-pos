const { app, BrowserWindow, dialog } = require("electron");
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
    NOOR_HOST: "0.0.0.0",
    NOOR_PORT: port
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

async function openApp() {
  const window = new BrowserWindow({
    width: 1280,
    height: 850,
    minWidth: 900,
    minHeight: 650,
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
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
