from __future__ import annotations

import json
from pathlib import Path

from student_agent.results import load_runs, record_run, workflow_sha
from student_agent.verify import verify_submission

REPO = Path(__file__).resolve().parents[1]


def _by_name(checks):
    return {c.name.split(". ", 1)[1]: c for c in checks}


def test_record_run_appends_numbers_and_code_hash(tmp_path: Path) -> None:
    (tmp_path / "src" / "student_agent").mkdir(parents=True)
    (tmp_path / "src" / "student_agent" / "workflow.py").write_text("x = 1\n")
    stats = {"requests": 10, "server_calls": 12, "cache_hits": 1, "retries": 2,
             "failures": {"transient": 1}}
    record_run(tmp_path, note="fault=0.05", solver="s", cases=3, stats=stats, fallbacks=1)
    record_run(tmp_path, note="fault=0.2", solver="s", cases=3, stats=stats, fallbacks=2)
    runs = load_runs(tmp_path)
    assert [r["note"] for r in runs] == ["fault=0.05", "fault=0.2"]
    assert runs[0]["server_calls"] == "12" and runs[0]["failures"] == "1"
    assert runs[1]["workflow_sha"] == workflow_sha(tmp_path)


def test_verify_reports_each_missing_piece(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("MCP_API_KEY", raising=False)  # .env decides
    (tmp_path / ".env").write_text("MCP_API_KEY=sk-team-2A99_short\n")
    (tmp_path / "ARCHITECTURE.md").write_text("| Coordinator | TODO |\n")
    checks = _by_name(verify_submission(tmp_path, "2A20260001"))
    assert not checks[".env key"].ok
    assert not checks["input data"].ok
    assert not checks["ARCHITECTURE.md"].ok
    assert "TODO" in checks["ARCHITECTURE.md"].detail
    assert not checks["report"].ok


def test_verify_flags_direct_reads_of_server_files(tmp_path: Path) -> None:
    code = tmp_path / "src" / "student_agent"
    code.mkdir(parents=True)
    (code / "cli.py").write_text('WORLD = "mock-data/world.json"  # given infrastructure\n')
    assert _by_name(verify_submission(tmp_path, "2A20260001"))["data only through MCP"].ok
    (code / "workflow.py").write_text('DATA = open("mock-data/world.json").read()\n')
    checks = _by_name(verify_submission(tmp_path, "2A20260001"))
    assert not checks["data only through MCP"].ok
    assert "workflow.py" in checks["data only through MCP"].detail
    assert "skipped" in checks["evidence provenance"].detail


def test_verify_checks_the_report(tmp_path: Path, monkeypatch) -> None:
    report = tmp_path / "report" / "individual"
    report.mkdir(parents=True)
    (report / "2A20260001_NguyenVanAn.md").write_text(
        (REPO / "report" / "individual" / "TEMPLATE.md").read_text(encoding="utf-8"),
        encoding="utf-8")
    detail = _by_name(verify_submission(tmp_path, "2A20260001"))["report"].detail
    assert "<điền" in detail
    filled = "Bài là mô phỏng. Ghi nhận hỗ trợ: không. " + " ".join(str(i) for i in range(9))
    (report / "2A20260001_NguyenVanAn.md").write_text(filled, encoding="utf-8")
    assert _by_name(verify_submission(tmp_path, "2A20260001"))["report"].ok


def test_starter_repo_files_used_by_verify_exist() -> None:
    assert (REPO / "report" / "individual" / "TEMPLATE.md").is_file()
    assert json.loads((REPO / "contracts" / "registry" / "variants.json").read_text())
