"""Catalogue crawl parsing + selection (offline; uses a saved index page)."""

from wesnothstats.crawl import Catalogue, parse_day
from wesnothstats.download import select_from_catalogue

DAY_HTML = """
<table>
<tr>
<td><a href="Ladder_Competitive_Maps_Turn_3_(111).bz2">Ladder_Competitive_Maps_Turn_3_(111).bz2</a></td>
<td>2026-12-04 12:00</td><td>15K</td>
<td class="indexcoldesc"><i>title</i>: <b>Ladder game</b> <i>modifications</i>: <b></b>
<i>era</i>: <b>Ladder Era</b> <i>players</i>:  Bob, Sue</td>
</tr>
<tr>
<td><a href="2p__Friendly_Turn_2_(222).bz2">2p__Friendly_Turn_2_(222).bz2</a></td>
<td>2026-12-04 13:00</td><td>8K</td>
<td class="indexcoldesc"><i>title</i>: <b>Casual</b> <i>era</i>: <b>era_default</b>
<i>players</i>:  Ann, Ben, Cal</td>
</tr>
</table>
"""


def test_parse_day_extracts_metadata_and_flags_ladder():
    entries = parse_day(DAY_HTML, "1.18", "1.18/2026/12/04")
    assert len(entries) == 2
    ladder, casual = entries
    assert ladder.is_ladder and ladder.era == "Ladder Era"
    assert ladder.n_players == 2
    assert ladder.size_bytes == 15 * 1024
    assert ladder.date == "2026-12-04"
    assert not casual.is_ladder and casual.n_players == 3


def test_selection_is_ladder_only_and_2p_by_default(tmp_path):
    cat = Catalogue(tmp_path / "c.sqlite")
    d = "1.18/2026/12/04"
    cat.upsert(parse_day(DAY_HTML, "1.18", d))
    sel = select_from_catalogue(cat, release="1.18")
    assert [r["name"] for r in sel] == ["Ladder_Competitive_Maps_Turn_3_(111).bz2"]

    allrows = select_from_catalogue(cat, release="1.18", filter_mode="all", only_2p=False)
    assert len(allrows) == 2


def test_catalogue_is_idempotent(tmp_path):
    cat = Catalogue(tmp_path / "c.sqlite")
    d = "1.18/2026/12/04"
    cat.upsert(parse_day(DAY_HTML, "1.18", d))
    cat.upsert(parse_day(DAY_HTML, "1.18", d))
    assert cat.count() == 2
    assert cat.count_ladder() == 1


NONLADDER_HTML = """
<table><tr>
<td><a href="2p__Den_of_Onis_+__(ladder)_Turn_1_(9).bz2">2p__Den_of_Onis_+__(ladder)_Turn_1_(9).bz2</a></td>
<td>2026-12-04 12:00</td><td>10K</td>
<td class="indexcoldesc"><i>title</i>: <b>SadgeOtter's game</b> <i>era</i>: <b>Ageless Era</b>
<i>players</i>:  A, B</td>
</tr></table>
"""


def test_ladder_flag_follows_the_era_not_the_map_name():
    # "(ladder)" in the map/file name is not a ladder game; the era is.
    entries = parse_day(NONLADDER_HTML, "1.18", "1.18/2026/12/04")
    assert entries and not entries[0].is_ladder


def test_ladder_era_variants_are_ladder():
    for era in ("ladder_era", "ladder_test_era", "ranked_era", "Ladder Era"):
        html = DAY_HTML.replace("<b>Ladder Era</b>", f"<b>{era}</b>")
        assert parse_day(html, "1.18", "1.18/2026/12/04")[0].is_ladder


AFTERLIFE_HTML = """
<table>
<tr>
<td><a href="Afterlife_Random_Turn_21_(24305).bz2">Afterlife_Random_Turn_21_(24305).bz2</a></td>
<td>2026-12-05 12:00</td><td>27K</td>
<td class="indexcoldesc"><i>title</i>: <b>Afterlife Rated #82734!</b>
<i>modifications</i>: <b>Rav_XP_Mod,plan_unit_advance</b>
<i>era</i>: <b>Afterlife_era_default</b> <i>players</i>:  hanry, AfterBot, amir, AfterBot</td>
</tr>
<tr>
<td><a href="Afterlife_Random_Turn_9_(9).bz2">Afterlife_Random_Turn_9_(9).bz2</a></td>
<td>2026-12-05 12:01</td><td>20K</td>
<td class="indexcoldesc"><i>title</i>: <b>Afterlife UnRated. Half time limit.</b>
<i>era</i>: <b>Afterlife_era_default</b> <i>players</i>:  a, AfterBot, b, AfterBot</td>
</tr>
</table>
"""


def test_afterlife_rated_is_flagged_and_unrated_is_not():
    entries = parse_day(AFTERLIFE_HTML, "1.18", "1.18/2026/12/05")
    rated, unrated = entries
    assert rated.is_afterlife_rated and not rated.is_ladder
    assert rated.n_players == 4
    assert not unrated.is_afterlife_rated


def test_afterlife_rated_requires_the_precise_official_scheme():
    # The official series is created by AfterBot on the Afterlife_era_default era
    # with an "Afterlife Rated #<n>!" title.  Both the era and the numbered
    # title are required, so look-alike lobbies on other eras are not counted.
    def one(era, title, players="a, AfterBot, b, AfterBot"):
        html = DAY_HTML.replace(
            "<td class=\"indexcoldesc\"><i>title</i>: <b>Ladder game</b> "
            "<i>modifications</i>: <b></b>\n<i>era</i>: <b>Ladder Era</b> "
            "<i>players</i>:  Bob, Sue</td>",
            f"<td class=\"indexcoldesc\"><i>title</i>: <b>{title}</b> "
            f"<i>era</i>: <b>{era}</b> <i>players</i>:  {players}</td>")
        return parse_day(html, "1.18", "1.18/2026/12/05")[0]

    # exact scheme on the right era -> flagged
    assert one("Afterlife_era_default", "Afterlife Rated #82734!").is_afterlife_rated
    # look-alikes the loose matcher used to admit -> not flagged
    assert not one("era_default", "AfterLife Rated unofficial").is_afterlife_rated
    assert not one("era_default", "AfterLife Rated: we do it ourselves").is_afterlife_rated
    # right era but not rated / not numbered -> not flagged
    assert not one("Afterlife_era_default", "Afterlife UnRated. Half time limit.").is_afterlife_rated
    assert not one("Afterlife_era_default", "Afterlife Rated friendly").is_afterlife_rated
    # AfterBot presence alone is not enough (other hosts run it too), and its
    # absence is not disqualifying (the index often omits the players field).
    assert not one("era_dunefolk", "Mini Maps League #1!").is_afterlife_rated
    assert one("Afterlife_era_default", "Afterlife Rated #5!", players="").is_afterlife_rated


def test_balanced_era_is_not_ladder_scope():
    # "Ladder_Era_Balanced" starts with "ladder" but is a modded balance variant,
    # not the competitive ladder; Balanced-Era games are not regarded.
    html = DAY_HTML.replace("<b>Ladder Era</b>", "<b>Ladder_Era_Balanced</b>")
    assert not parse_day(html, "1.18", "1.18/2026/12/04")[0].is_ladder
    html = DAY_HTML.replace("<b>Ladder Era</b>", "<b>Ranked Balanced Era</b>")
    assert not parse_day(html, "1.18", "1.18/2026/12/04")[0].is_ladder


def test_afterlife_selection_ignores_the_2p_gate(tmp_path):
    cat = Catalogue(tmp_path / "c.sqlite")
    d = "1.18/2026/12/05"
    cat.upsert(parse_day(AFTERLIFE_HTML, "1.18", d))
    cat.upsert(parse_day(DAY_HTML, "1.18", "1.18/2026/12/04"))
    sel = select_from_catalogue(cat, release="1.18", filter_mode="afterlife")
    # Only the rated game, despite its four sides (the rated series is a 2v2).
    assert [r["name"] for r in sel] == ["Afterlife_Random_Turn_21_(24305).bz2"]
    assert cat.count_afterlife_rated() == 1


def test_catalogue_migrates_and_backfills_afterlife_flag(tmp_path):
    import sqlite3
    path = tmp_path / "c.sqlite"
    db = sqlite3.connect(path)
    db.executescript(
        "CREATE TABLE entries (url TEXT PRIMARY KEY, release TEXT, date TEXT, name TEXT, "
        "mtime TEXT, size_bytes INTEGER, title TEXT, era TEXT, mods TEXT, players TEXT, "
        "n_players INTEGER, is_ladder INTEGER, crawled_at REAL);")
    db.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("u", "1.18", "2026-01-01", "n", "", 1, "Afterlife Rated #5!",
                "Afterlife_era_default", "", "a, AfterBot", 4, 0, 0.0))
    db.commit()
    db.close()
    # Opening through Catalogue adds the column and backfills it from the title.
    cat = Catalogue(path)
    assert cat.count_afterlife_rated() == 1
