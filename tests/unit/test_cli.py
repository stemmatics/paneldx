import pytest

from paneldx.cli import main
from tests.factories import make_panel

WRITERS = {
    "csv": lambda df, path: df.to_csv(path, index=False),
    "tsv": lambda df, path: df.to_csv(path, sep="\t", index=False),
    "json": lambda df, path: df.to_json(path),
    "parquet": lambda df, path: df.to_parquet(path, index=False),
    "feather": lambda df, path: df.to_feather(path),
    "xlsx": lambda df, path: df.to_excel(path, index=False),
}
NEEDS = {"parquet": "pyarrow", "feather": "pyarrow", "xlsx": "openpyxl"}


def write(df, path, fmt):
    if fmt in NEEDS:
        pytest.importorskip(NEEDS[fmt])
    WRITERS[fmt](df, path)


@pytest.mark.parametrize("fmt", ["csv", "tsv", "json", "parquet", "feather", "xlsx"])
def test_each_loader_round_trips(tmp_path, fmt):
    path = tmp_path / f"panel.{fmt}"
    write(make_panel(), path, fmt)
    assert main(["audit", str(path), "--time", "period", "--key", "uid", "--quiet"]) == 0


def test_a_missing_reader_names_the_extra_to_install(tmp_path, monkeypatch):
    """The CLI abstains with an install command rather than a traceback."""
    import paneldx.cli as cli

    def missing(path):
        raise ImportError("No module named 'pyarrow'", name="pyarrow")

    monkeypatch.setitem(cli._LOADERS, ".parquet", missing)
    path = tmp_path / "panel.parquet"
    path.write_bytes(b"not a dataset")

    with pytest.raises(SystemExit, match=r'pip install "paneldx\[parquet\]"'):
        main(["audit", str(path), "--time", "period"])


def test_html_is_written(tmp_path):
    path = tmp_path / "panel.csv"
    make_panel().to_csv(path, index=False)
    out = tmp_path / "report.html"
    code = main(
        ["audit", str(path), "--time", "period", "--key", "uid", "--html", str(out), "--quiet"]
    )
    assert code == 0
    assert out.exists() and out.stat().st_size > 1000


def test_unreadable_format_is_rejected(tmp_path):
    path = tmp_path / "panel.xyz"
    path.write_text("nope")
    with pytest.raises(SystemExit, match="don't know how to read"):
        main(["audit", str(path), "--time", "period"])


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(SystemExit, match="no such file"):
        main(["audit", str(tmp_path / "ghost.csv"), "--time", "period"])


def test_bad_input_has_no_traceback(tmp_path):
    path = tmp_path / "panel.csv"
    make_panel(n_entities=30).to_csv(path, index=False)
    with pytest.raises(SystemExit) as exc:
        main(["audit", str(path), "--time", "nope"])
    assert "paneldx:" in str(exc.value)
    assert "Traceback" not in str(exc.value)


def _audit_json(tmp_path, *extra):
    import json

    path = tmp_path / "panel.csv"
    make_panel().to_csv(path, index=False)
    out = tmp_path / "audit.json"
    args = ["audit", str(path), "--time", "period", "--key", "uid", "--quiet"]
    code = main([*args, "--json", str(out), *extra])
    return code, json.loads(out.read_text(encoding="utf-8"))


def test_cli_has_no_counter_finding_by_default(tmp_path, capsys):
    code, report = _audit_json(tmp_path)
    assert code == 0
    assert not [f for f in report["findings"] if f["code"].startswith("counters")]
    assert "cumulative counter" not in capsys.readouterr().out


def test_cli_counters_option_restores_the_finding(tmp_path, capsys):
    code, report = _audit_json(tmp_path, "--counters")
    assert code == 0
    assert [f["status"] for f in report["findings"] if f["code"] == "counters"] == ["warn"]
    assert "cumulative counter" in capsys.readouterr().out
