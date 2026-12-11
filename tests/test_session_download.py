import io
import zipfile

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bots import sessions as S  # noqa: E402


def test_download_one_report(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "ROOT", tmp_path)
    for name in ("2026-12-10_replay", "2026-12-11_live"):
        d = tmp_path / name
        d.mkdir()
        (d / "summary.md").write_text("# " + name)
        (d / "session.json").write_text("{}")
        (d / "trades.csv").write_text("id\n")
    data = S.export_one_zip("2026-12-11_live")
    names = sorted(zipfile.ZipFile(io.BytesIO(data)).namelist())
    assert names == ["2026-12-11_live/session.json", "2026-12-11_live/summary.md", "2026-12-11_live/trades.csv"]


def test_download_rejects_bad_names(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "ROOT", tmp_path)
    (tmp_path / "x").mkdir()
    for bad in ("", "..", "../x", "a/b", "a\\b", "C:x", "missing"):
        assert S.export_one_zip(bad) is None
