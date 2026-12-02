"""Report results script (task T23)."""
import importlib.util
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]


def load_script():
    spec = importlib.util.spec_from_file_location("report_results", ROOT / "scripts" / "report_results.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_rows_sections_and_types():
    rows = load_script().build_rows()
    sections = [r["section"] for r in rows]
    assert sections[0] == "replay"
    for s in ("replay", "var", "limit", "stress", "sweep_in_sample", "sweep_out_of_sample"):
        assert s in sections
    assert all(set(r) == {"section", "name", "metric", "value"} and type(r["value"]) is float for r in rows)
    assert sum(1 for r in rows if r["section"] == "replay") == 22
    assert sum(1 for r in rows if r["section"] == "var") == 32
    assert any(r["name"] == "best_value" and r["metric"] == "every_n" for r in rows)


def test_main_writes_csv(tmp_path):
    out = load_script().main(tmp_path / "x" / "app_results.csv")
    df = pd.read_csv(out)
    assert list(df.columns) == ["section", "name", "metric", "value"] and len(df) > 60
