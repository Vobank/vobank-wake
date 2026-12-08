"""The phone page's scripts must parse: one syntax error (an unescaped quote in a translation) breaks the page in every language."""
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "vobank_wake" / "web"
NODE = shutil.which("node")


@unittest.skipIf(NODE is None, "node is not installed (CI runners have it)")
class WebSyntax(unittest.TestCase):
    def test_every_script_parses(self):
        scripts = sorted(WEB.glob("*.js"))
        self.assertTrue(scripts, "no scripts found in " + str(WEB))
        for js in scripts:
            r = subprocess.run([NODE, "--check", str(js)], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, f"{js.name} does not parse:\n{r.stderr[-800:]}")


if __name__ == "__main__":
    unittest.main()
