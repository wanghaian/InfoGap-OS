from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from infogap.config import load_config
from infogap.pipeline import run_scan
import json


class Offline(TestCase):
    def test_demo(self):
        path = Path(__file__).resolve().parents[1] / "demo.json"
        with (
            TemporaryDirectory() as tmp,
            patch(
                "urllib.request.urlopen", side_effect=AssertionError("offline")
            ) as net,
        ):
            root = Path(tmp)
            _, _, run = run_scan(root, load_config(path), path)
            rows = json.loads(
                (root / "reports/opportunities.json").read_text(encoding="utf-8")
            )
            self.assertGreaterEqual(len(rows), 2)
            self.assertTrue((run / "05_quality_report.json").is_file())
            net.assert_not_called()


class DefaultSources(TestCase):
    def test_cli_uses_fixture_unless_overridden(self):
        from infogap.cli import main
        from unittest.mock import Mock

        with patch("infogap.cli.run_scan", return_value=([], Mock(), Path("demo"))) as scan, patch("builtins.print"):
            for argv in ([], ["scan"], ["run"]):
                main(argv)
                self.assertEqual(scan.call_args.args[1]["sources"][0]["url"], "fixture:sample")
