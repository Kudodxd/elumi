import os
import subprocess
from pathlib import Path

RUN = Path(__file__).resolve().parent.parent / "run.sh"


def fake_python(folder, name, version):
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    code = 0 if version >= (3, 10) else 1
    p.write_text(f"#!/bin/bash\nexit {code}\n")
    p.chmod(0o755)
    return p


def run(tmp_path, search):
    env = {**os.environ, "MANDICH_VENV": str(tmp_path / "none"), "MANDICH_SEARCH_PATH": search}
    return subprocess.run([str(RUN), "--print-python"], env=env, capture_output=True, text=True)


def test_skips_old_python(tmp_path):
    fake_python(tmp_path / "a", "python3", (3, 9))
    good = fake_python(tmp_path / "b", "python3", (3, 12))
    r = run(tmp_path, f"{tmp_path/'a'}:{tmp_path/'b'}")
    assert r.returncode == 0 and r.stdout.strip() == str(good)


def test_clear_message_when_only_old_python(tmp_path):
    fake_python(tmp_path / "a", "python3", (3, 9))
    r = run(tmp_path, str(tmp_path / "a"))
    assert r.returncode == 1 and "3.10" in r.stderr
