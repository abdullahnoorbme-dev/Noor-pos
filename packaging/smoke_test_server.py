import os
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen


executable = os.path.abspath(sys.argv[1])
port = "5019"
with tempfile.TemporaryDirectory(prefix="noor-pos-smoke-") as data_dir:
    env = os.environ.copy()
    env.update(
        NOOR_DATA=data_dir,
        NOOR_HOST="127.0.0.1",
        NOOR_INSTANCE_TOKEN="bundled-server-smoke-test",
        NOOR_PORT=port,
    )
    process = subprocess.Popen(
        [executable],
        cwd=os.path.dirname(executable),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("Bundled server exited before becoming ready.")
            try:
                with urlopen(f"http://127.0.0.1:{port}/internal/health", timeout=2) as health:
                    if health.status != 204 or health.headers.get("X-Noor-Instance") != env["NOOR_INSTANCE_TOKEN"]:
                        raise RuntimeError("Bundled server health check returned the wrong instance.")
                with urlopen(f"http://127.0.0.1:{port}/setup", timeout=2) as response:
                    body = response.read().decode("utf-8")
                    if response.status == 200 and "Welcome to Noor POS" in body:
                        break
            except (TimeoutError, URLError, OSError):
                time.sleep(0.5)
        else:
            raise RuntimeError("Bundled server did not serve the setup page.")
    except Exception as error:
        process.terminate()
        try:
            output, _ = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            output, _ = process.communicate()
        raise RuntimeError(f"{error}\nBundled server output:\n{output}") from error
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

print("Bundled NOOR POS server smoke test passed.")
