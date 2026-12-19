import os
import subprocess
import sys
from pathlib import Path


def test_cli(tmp_path: Path) -> None:
    def run(*args: str) -> str:
        return subprocess.run(
            [sys.executable, "-m", "hive", *args],
            env={**os.environ, "HIVE_DATA_DIR": str(tmp_path)},
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    assert "Local notes" in run()
    assert "No matching notes" in run("search", "bees")
    assert not (tmp_path / "hive.sqlite3").exists()
    assert "Saved note" in run("add", "Garden", "Wild bees", "--source", "journal")
    result = run("search", "bees")
    assert "Wild bees" in result and "journal" in result
