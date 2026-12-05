"""CLI wiring: every subcommand parses, and `all` composes without AttributeError."""

import pytest

from wesnothstats import cli


@pytest.mark.parametrize("argv", [
    ["crawl", "--months", "1"],
    ["crawl", "--year", "2026", "--month", "12", "--force"],
    ["download", "--limit", "5"],
    ["download", "--all", "--any-players"],
    ["decide"],
    ["analyse", "--source", "surrender"],
    ["report", "--source", "all", "--bootstrap", "10"],
    ["report", "--compare"],
    ["report", "--afterlife"],
    ["report", "--both"],
    ["all", "--months", "1", "--limit", "10"],
])
def test_subcommands_parse(argv):
    args = cli.build_parser().parse_args(argv)
    assert callable(args.func)


def test_all_wiring_gives_subcommands_their_attributes(monkeypatch):
    calls = []

    def fake(name):
        def _f(args):
            calls.append(name)
            # These are exactly the attributes the composed commands read.
            for attr in ("filter_all", "year", "month", "force", "manifest",
                         "source", "bootstrap", "limit", "any_players",
                         "date_from", "date_to", "state_root", "workers"):
                assert hasattr(args, attr), f"{name} missing {attr}"
            return 0
        return _f

    monkeypatch.setattr(cli, "cmd_crawl", fake("crawl"))
    monkeypatch.setattr(cli, "cmd_download", fake("download"))
    monkeypatch.setattr(cli, "cmd_decide", fake("decide"))
    monkeypatch.setattr(cli, "cmd_report", fake("report"))

    args = cli.build_parser().parse_args(["all", "--months", "1"])
    assert cli.cmd_all(args) == 0
    assert calls == ["crawl", "download", "decide", "report"]


def test_all_stops_on_first_failure(monkeypatch):
    calls = []

    def ok(args):
        calls.append("ok")
        return 0

    def fail(args):
        calls.append("fail")
        return 2

    monkeypatch.setattr(cli, "cmd_crawl", ok)
    monkeypatch.setattr(cli, "cmd_download", fail)
    monkeypatch.setattr(cli, "cmd_decide", ok)
    monkeypatch.setattr(cli, "cmd_report", ok)

    args = cli.build_parser().parse_args(["all"])
    assert cli.cmd_all(args) == 1
    assert calls == ["ok", "fail"]


def _afterlife_store(root):
    from wesnothstats.models import KIND_AFTERLIFE_RATED, Game, Side
    from wesnothstats.store import Store
    store = Store(root / "store")
    g = Game(file="a", kind=KIND_AFTERLIFE_RATED, decided=True,
             decision_source="surrender", decision_confidence="exact",
             decision_reason="surrender", winner_side=1, loser_side=3,
             winner_player="W", loser_player="L", date="2025-01-01")
    g.sides = [Side(number=1, player="W", faction="Loyalists", team_name="West"),
               Side(number=3, player="L", faction="Undead", team_name="East")]
    store.append([g], "s0")
    return store


def test_report_both_writes_two_separate_files(tmp_path, capsys):
    # The user's contract: two reports, two files. The ladder report must not
    # contain the Afterlife analytics and vice versa.
    _afterlife_store(tmp_path)
    args = cli.build_parser().parse_args(
        ["--state-root", str(tmp_path), "report", "--both"])
    assert cli.cmd_report(args) == 0
    ladder = (tmp_path / "report" / "index.html").read_text()
    afterlife = (tmp_path / "report" / "afterlife.html").read_text()
    assert "Afterlife Rated" not in ladder
    assert "Afterlife Rated" in afterlife
    assert "Team &amp; seat balance" not in ladder
    assert "Team &amp; seat balance" in afterlife


def test_report_afterlife_needs_afterlife_games(tmp_path, capsys):
    from wesnothstats.models import KIND_LADDER, Game
    from wesnothstats.store import Store
    store = Store(tmp_path / "store")
    g = Game(file="a", kind=KIND_LADDER, decided=True, decision_source="surrender",
             winner_side=1, loser_side=2, winner_player="W", loser_player="L")
    store.append([g], "s0")
    args = cli.build_parser().parse_args(
        ["--state-root", str(tmp_path), "report", "--afterlife"])
    assert cli.cmd_report(args) == 2
    assert "no Afterlife games" in capsys.readouterr().err


def test_report_both_fails_loudly_and_writes_nothing(tmp_path, capsys):
    # `--both` promises two reports. A ladder-only store must make it fail
    # rather than quietly emit a lone ladder report that looks like the pair.
    from wesnothstats.models import KIND_LADDER, Game
    from wesnothstats.store import Store
    store = Store(tmp_path / "store")
    g = Game(file="a", kind=KIND_LADDER, decided=True, decision_source="surrender",
             winner_side=1, loser_side=2, winner_player="W", loser_player="L")
    store.append([g], "s0")
    (tmp_path / "report").mkdir()
    args = cli.build_parser().parse_args(
        ["--state-root", str(tmp_path), "report", "--both"])
    assert cli.cmd_report(args) == 2
    err = capsys.readouterr().err
    assert "no Afterlife games" in err
    assert "nothing was written" in err
    # The check runs before any write: no stale/partial pair on disk.
    assert not (tmp_path / "report" / "index.html").exists()
    assert not (tmp_path / "report" / "afterlife.html").exists()
