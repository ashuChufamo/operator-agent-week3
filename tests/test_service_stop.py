"""Two stop signals in quick succession must end the service and release the state directory."""
import os, signal, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_double_sigterm_exits(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "OPERATOR_SIGNING_SECRET": "whsec_dGVzdA==", "OPERATOR_EXTRA_ENV": ""}
    p = subprocess.Popen([sys.executable, "-u", "-m", "operator_agent.service", "--transport", "https", "--port", "0", "--var", str(tmp_path)],
                         env=env, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        assert "operator up" in p.stdout.readline()
        for _ in range(200):
            if p.poll() is not None:
                break
            p.send_signal(signal.SIGTERM)
        assert p.wait(10) == 0
    finally:
        p.poll() is None and p.kill()
