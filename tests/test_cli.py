import json
import os

import pytest

from social_autopilot.cli import main
from social_autopilot.queue import DraftQueue


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    return tmp_path


def queue_of(workdir):
    return DraftQueue(workdir / ".social-autopilot" / "queue.json")


def test_init_refuses_overwrite(workdir, capsys):
    assert main(["init"]) == 2
    assert "already exists" in capsys.readouterr().err
    assert main(["init", "--force"]) == 0


def test_version(capsys):
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert "social-autopilot" in capsys.readouterr().out


def test_platforms(capsys):
    assert main(["platforms"]) == 0
    out = capsys.readouterr().out
    assert "x " in out and "adapter" in out and "stub" in out


def test_calendar_json(workdir, capsys):
    assert main(["calendar", "--json", "--out", "cal.json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert len(data) == 6
    assert (workdir / "cal.json").exists()


def test_calendar_markdown(workdir, capsys):
    assert main(["calendar"]) == 0
    assert "| Date |" in capsys.readouterr().out


def test_pack(workdir, capsys):
    assert main(["pack", "Late invoices"]) == 0
    out = capsys.readouterr().out
    assert "Hooks:" in out and "Hashtags:" in out
    assert main(["pack", "Late invoices", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["topic"] == "Late invoices"


def test_rewrite_selected_platforms(workdir, capsys):
    assert main(["rewrite", "Late invoices", "--platforms", "x,bluesky", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [v["platform"] for v in data] == ["x", "bluesky"]
    assert main(["rewrite", "Late invoices", "--platforms", "x"]) == 0
    assert "=== x (" in capsys.readouterr().out


def test_rewrite_unknown_platform(workdir, capsys):
    assert main(["rewrite", "idea", "--platforms", "orkut"]) == 2
    assert "unknown platform" in capsys.readouterr().err


def test_full_review_flow(workdir, capsys):
    assert main(["pipeline"]) == 0
    out = capsys.readouterr().out
    assert "36 new drafts" in out and "approve" in out

    assert main(["queue", "list", "--platform", "x"]) == 0
    first_id = capsys.readouterr().out.split()[0]

    assert main(["publish", "--ignore-schedule"]) == 0
    assert "No approved drafts" in capsys.readouterr().out

    assert main(["approve", first_id]) == 0
    assert main(["publish", "--ignore-schedule"]) == 0
    out = capsys.readouterr().out
    assert "[dry run]" in out and "Nothing was sent" in out
    assert queue_of(workdir).get(first_id).status == "approved"

    assert main(["publish", "--ignore-schedule", "--live"]) == 0
    assert "X_USER_ACCESS_TOKEN" in capsys.readouterr().out

    assert main(["edit", first_id, "--text", "Edited by a human"]) == 0
    assert queue_of(workdir).get(first_id).status == "draft"

    assert main(["queue", "show", first_id]) == 0
    assert "Edited by a human" in capsys.readouterr().out


def test_approve_all_and_reject(workdir, capsys):
    main(["pipeline", "--stop-after", "drafts"])
    assert main(["approve", "--all", "--platform", "bluesky"]) == 0
    q = queue_of(workdir)
    assert q.counts()["approved"] == 6
    some = q.filter(platform="threads")[0].id
    assert main(["reject", some]) == 0
    assert queue_of(workdir).get(some).status == "rejected"


def test_approve_nothing(workdir, capsys):
    assert main(["approve"]) == 2
    assert "nothing to approve" in capsys.readouterr().err


def test_unknown_id(workdir, capsys):
    main(["pipeline", "--stop-after", "drafts"])
    assert main(["approve", "deadbeef"]) == 2
    assert "no draft" in capsys.readouterr().err


def test_edit_from_file(workdir):
    main(["pipeline", "--stop-after", "drafts"])
    draft_id = queue_of(workdir).drafts[0].id
    (workdir / "post.txt").write_text("From a file", encoding="utf-8")
    assert main(["edit", draft_id, "--file", "post.txt"]) == 0
    assert queue_of(workdir).get(draft_id).text == "From a file"
    assert main(["edit", draft_id]) == 2


def test_export(workdir, capsys):
    main(["pipeline", "--stop-after", "drafts"])
    main(["approve", "--all", "--platform", "instagram"])
    capsys.readouterr()
    assert main(["queue", "export", "--out", "approved.md"]) == 0
    text = (workdir / "approved.md").read_text(encoding="utf-8")
    assert text.count("## instagram") == 6
    assert main(["queue", "export", "--status", "draft", "--platform", "x"]) == 0
    assert "# Draft drafts" in capsys.readouterr().out


def test_queue_list_empty(workdir, capsys):
    assert main(["queue", "list"]) == 0
    assert "empty" in capsys.readouterr().out


def test_queue_show_needs_id(workdir, capsys):
    assert main(["queue", "show"]) == 2


def test_analyze(workdir, capsys, engagement_csv):
    assert main(["analyze", str(engagement_csv), "--out", "report.md"]) == 0
    assert "Engagement summary" in capsys.readouterr().out
    assert (workdir / "report.md").exists()
    assert main(["analyze", str(engagement_csv), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["total_posts"] == 108


def test_analyze_missing_csv(workdir, capsys):
    assert main(["analyze", "nope.csv"]) == 2


def test_pipeline_config_changed(workdir, capsys):
    main(["pipeline", "--stop-after", "calendar"])
    cfg = workdir / "social-autopilot.yaml"
    cfg.write_text(cfg.read_text().replace("weeks: 2", "weeks: 1"))
    assert main(["pipeline"]) == 2
    assert "--restart" in capsys.readouterr().err
    assert main(["pipeline", "--restart", "--stop-after", "calendar"]) == 0


def test_missing_config(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["calendar"]) == 2
    assert "not found" in capsys.readouterr().err


def test_named_provider_without_key(workdir, capsys):
    assert main(["--provider", "anthropic", "calendar"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


def test_state_dir_override(workdir, capsys):
    main(["pipeline", "--stop-after", "drafts"])
    other = workdir / "elsewhere"
    assert main(["--state-dir", os.fspath(other), "queue", "list"]) == 0
    assert "empty" in capsys.readouterr().out
