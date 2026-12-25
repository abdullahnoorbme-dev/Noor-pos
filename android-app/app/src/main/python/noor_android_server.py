import os
import secrets
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen

_server = None
_server_thread = None
_server_lock = threading.Lock()


def start(app_files_dir, listen_host="127.0.0.1"):
    global _server, _server_thread
    with _server_lock:
        if _server_thread and _server_thread.is_alive():
            return

        app_files_dir = os.path.abspath(app_files_dir)
        server_dir = os.path.join(app_files_dir, "noor-pos", "server")
        if not os.path.isfile(os.path.join(server_dir, "app.py")):
            raise RuntimeError("The bundled NOOR POS application files are missing.")

        data_dir = os.path.join(app_files_dir, "noor-pos-data")
        os.makedirs(data_dir, exist_ok=True)
        os.environ["NOOR_DATA"] = data_dir
        os.environ["NOOR_HOST"] = "127.0.0.1"
        os.environ["NOOR_PORT"] = "5001"
        os.environ["NOOR_INSTANCE_TOKEN"] = secrets.token_urlsafe(32)
        if server_dir not in sys.path:
            sys.path.insert(0, server_dir)

        import app as noor_app
        from waitress import create_server

        noor_app.auto_backup(force=False)
        noor_app.start_backup_scheduler()
        _server = create_server(noor_app.app, host=listen_host, port=5001, threads=6)
        _server_thread = threading.Thread(
            target=_server.run,
            name="noor-pos-local-server",
            daemon=True,
        )
        _server_thread.start()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if not _server_thread.is_alive():
                _server.close()
                _server = None
                _server_thread = None
                raise RuntimeError("The local NOOR POS server stopped during startup.")
            try:
                with urlopen("http://127.0.0.1:5001/internal/health", timeout=1) as response:
                    if response.status == 204:
                        return
            except (TimeoutError, URLError, OSError):
                time.sleep(0.2)
        _server.close()
        _server = None
        _server_thread = None
        raise RuntimeError("NOOR POS server did not become ready. Close any other app using port 5001 and try again.")


def stop():
    global _server, _server_thread
    with _server_lock:
        thread = _server_thread
        if _server:
            _server.close()
        _server = None
        _server_thread = None
    if thread and thread is not threading.current_thread():
        thread.join(timeout=5)
