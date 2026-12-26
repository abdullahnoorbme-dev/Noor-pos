const { contextBridge, ipcRenderer } = require("electron");

// Expose only the updater action; keep Node and Electron APIs inaccessible to the page.
contextBridge.exposeInMainWorld("noorUpdater", {
  checkForUpdates: () => ipcRenderer.invoke("noor:check-for-updates")
});
