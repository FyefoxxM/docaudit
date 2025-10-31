
from pathlib import Path
import subprocess
import sys
import os

def test_docaudit_smoke(tmp_path: Path):
    # make a tiny project
    proj = tmp_path / "proj"
    (proj / "src").mkdir(parents=True)
    py = proj / "src" / "app.py"
    py.write_text("import os\n\ndef foo(x):\n    return os.getenv('FOO')\n", encoding="utf-8")
    readme = proj / "README.md"
    readme.write_text("We call `bar()` in examples.\n", encoding="utf-8")
    env = proj / ".env"
    env.write_text("BAR=baz\n", encoding="utf-8")
    # run the console script against that project path
    # use 'python -m docaudit' to ensure module import works in tests
    res = subprocess.run([sys.executable, "-c", "import docaudit,sys; sys.exit(docaudit.main())", str(proj)], capture_output=True, text=True)
    assert res.returncode in (0,1)  # should not crash
    assert "DocAudit Report" in res.stdout
