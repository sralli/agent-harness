"""import-linter must fail when core imports an adapter (deliberately bad fixture)."""

import shutil
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
LINT = [str(Path(sys.executable).parent / "lint-imports")]


def _lint(cwd: Path, extra_path: Path) -> subprocess.CompletedProcess[str]:
    env = {"PYTHONPATH": f"{extra_path}", "PATH": "/usr/bin:/bin"}
    return subprocess.run(
        [*LINT, "--config", str(cwd / ".importlinter")],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
    )


def test_real_tree_passes() -> None:
    env = {"PYTHONPATH": f"{BACKEND / 'src'}:{BACKEND}", "PATH": "/usr/bin:/bin"}
    out = subprocess.run([*LINT], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


def test_core_importing_an_adapter_fails(tmp_path: Path) -> None:
    shutil.copytree(BACKEND / "src" / "harness", tmp_path / "harness")
    shutil.copytree(BACKEND / "harness_sdk", tmp_path / "harness_sdk")
    shutil.copy(BACKEND / ".importlinter", tmp_path / ".importlinter")
    (tmp_path / "harness" / "core" / "bad_fixture.py").write_text(
        "from harness.adapters.fake_model import FakeModel\n\nBAD = FakeModel\n"
    )
    out = _lint(tmp_path, tmp_path)
    assert out.returncode != 0
    assert "core imports domain and ports only" in out.stdout + out.stderr
