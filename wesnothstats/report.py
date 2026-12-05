"""Report and visualisation (plan §8.1).

Everything is a file — PNG charts embedded as base64 in self-contained HTML
(open it in the user's browser: no server, no display, H1).  There are **two
reports, one per corpus**, because the 1v1 ladder and the 4-side Afterlife
Rated scenario are different games decided by different rules and must never be read
as one dataset:

* ``index.html`` — the ladder report (:func:`build_report`), unchanged;
* ``afterlife.html`` — the Afterlife Rated report
  (:func:`build_afterlife_report`), with its own palette and chart shapes so no
  figure can be mistaken for a ladder figure.

The ladder charts are deliberately plain:

* matchup heatmap (row beats column), annotated with ``n``, low-``n`` cells grey;
* faction win-rate bars with Wilson CIs;
* player/faction rating plot with optional CI;
* surrender-turn hazard histogram;
* coverage funnel (crawled -> downloaded -> parsed -> decided);
* faction win-rate trend over time.

A stratum mix bar/badge is shown with every ladder figure so a `leader_death`
(reconstructed) result is never silently presented as exact.
"""

from __future__ import annotations

import base64
import html
import io
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless: never touch a display (H1)
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import analytics
from .store import Store

MIN_CELL_N = 20

# --- Afterlife Rated palette -------------------------------------------------
# A corpus gets its own visual identity so a reader cannot mistake an Afterlife
# chart for a ladder chart (they are different games, decided by different
# rules).  The ladder charts keep their original colours; these are the
# Afterlife set — warm/purple, distinct from the ladder's blue/green.
_AL_COLOR_TEAM = "#6b4f9e"
_AL_COLOR_SEAT = "#9e6b4f"
_AL_COLOR_FACTION = "#8a5a3c"
_AL_COLOR_BOT = "#4f6b9e"
_AL_COLOR_RATE = "#b03a5b"
_AL_COLOR_DIM = "#c9b8d8"
_AL_COLOR_TEMPO = "#7a8f3c"
_AL_COLOR_TREND = "#b0763a"
_AL_COLOR_RECRUIT = "#5a7a8a"
_AL_COLOR_MATCHUP = "PuOr_r"        # diverging, warm/purple — not the ladder's RdBu_r
# One warm hue per faction for the time-trend lines (a reader must not see the
# ladder's cool prop-cycle under an Afterlife title).
_AL_FACTION_COLORS = ["#6b4f9e", "#9e6b4f", "#8a5a3c", "#b03a5b",
                      "#7a8f3c", "#4f6b9e"]
_AL_TITLE_PREFIX = "Afterlife Rated — "

# Player names in the ladder corpus include translated CJK handles; without a
# CJK-capable font matplotlib renders them as tofu boxes.  Keep this list in
# sync with the fonts the report is expected to find on a dev box.
_CJK_FAMILIES = ("Noto Sans CJK SC", "Noto Sans SC", "Noto Sans CJK JP",
                 "Noto Sans CJK TC", "Noto Sans CJK KR", "WenQuanYi Zen Hei",
                 "WenQuanYi Micro Hei", "Droid Sans Fallback", "Source Han Sans SC")

_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")
_HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")
_CJK_DOWNLOAD = ("https://github.com/notofonts/noto-cjk/releases "
                 "(Noto Sans CJK), or your distro's `noto-sans-cjk-fonts` / "
                 "`google-noto-sans-cjk-fonts` package")


def _has_cjk(df) -> bool:
    """True when any player handle in ``df`` needs a CJK-capable glyph."""
    if df is None or df.empty:
        return False
    names = []
    for col in ("winner_player", "loser_player"):
        if col in df.columns:
            names += [str(v) for v in df[col].dropna().tolist()]
    return any(_CJK_RE.search(n) or _HANGUL_RE.search(n) for n in names)


def _configure_fonts() -> str | None:
    """Point matplotlib at a CJK-capable font when one exists.

    A font dropped into ``~/.local/share/fonts`` after matplotlib built its
    font cache is invisible until it is ``addfont``-ed, so register any user
    fonts found there before choosing a family.
    """
    import matplotlib.font_manager as fm
    if any(name in {f.name for f in fm.fontManager.ttflist} for name in _CJK_FAMILIES):
        pass
    else:
        user_fonts = Path.home() / ".local/share/fonts"
        if user_fonts.is_dir():
            for path in sorted(user_fonts.iterdir()):
                if path.suffix.lower() in (".otf", ".ttf", ".ttc"):
                    try:
                        fm.fontManager.addfont(str(path))
                    except (RuntimeError, OSError, ValueError):
                        continue
    names = {f.name for f in fm.fontManager.ttflist}
    chosen = next((c for c in _CJK_FAMILIES if c in names), None)
    if chosen:
        matplotlib.rcParams["font.sans-serif"] = [chosen, "DejaVu Sans"]
        matplotlib.rcParams["axes.unicode_minus"] = False
    return chosen


_configure_fonts()


def _fig_to_b64(fig) -> str:
    # bbox_inches="tight" trims to the drawn artists, leaving only pad_inches of
    # white — the 0.1" default is ~11px at 110 dpi, which crops the chart title
    # and edge tick labels against the image border.  Give every figure real
    # breathing room so nothing reads as clipped.
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight", pad_inches=0.3)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _img(b64: str, alt: str) -> str:
    return f'<img alt="{html.escape(alt)}" src="data:image/png;base64,{b64}"/>'


def heatmap_png(mm: dict, *, cmap: str = "RdBu_r",
                title: str | None = None) -> str | None:
    """P(row beats column) N×N grid, annotated with ``n``.

    ``cmap``/``title`` default to the ladder's presentation; the Afterlife
    report passes its own diverging palette and title so the same headline
    chart reads as a different corpus's figure (see the Afterlife palette
    above).  Defaults are unchanged, so the ladder report is byte-identical.
    """
    p, n = mm.get("p"), mm.get("n")
    if p is None or p.empty:
        return None
    facs = list(p.index)
    fig, ax = plt.subplots(figsize=(1.1 * len(facs) + 2, 1.0 * len(facs) + 1.5))
    data = p.values.astype(float)
    masked = np.ma.masked_invalid(data)
    im = ax.imshow(masked, cmap=cmap, vmin=0, vmax=1)
    ax.set_xticks(range(len(facs)), facs, rotation=45, ha="right")
    ax.set_yticks(range(len(facs)), facs)
    ax.set_xlabel("beaten by (column) →")
    ax.set_ylabel("row faction")
    for i in range(len(facs)):
        for j in range(len(facs)):
            if i == j:
                continue
            nn = int(n.values[i, j]) if not pd.isna(n.values[i, j]) else 0
            if nn == 0:
                ax.text(j, i, "—", ha="center", va="center", color="#999")
            elif nn < MIN_CELL_N:
                ax.add_patch(plt.Rectangle((j - .5, i - .5), 1, 1, color="#dddddd", zorder=2))
                ax.text(j, i, f"n={nn}", ha="center", va="center", color="#666", zorder=3)
            else:
                ax.text(j, i, f"{data[i, j]:.0%}\nn={nn}", ha="center", va="center",
                        color="black", fontsize=8, zorder=3)
    fig.colorbar(im, ax=ax, fraction=0.04, label="P(row beats column)")
    ax.set_title(title or f"Matchup matrix (grey = n < {MIN_CELL_N})")
    return _fig_to_b64(fig)


def faction_bars_png(fs: pd.DataFrame, title: str = "Faction strength",
                     color: str = "#4878a8") -> str | None:
    if fs is None or fs.empty:
        return None
    fig, ax = plt.subplots(figsize=(8, 0.45 * len(fs) + 1.5))
    y = np.arange(len(fs))
    xerr = [fs["win_rate"] - fs["ci_lo"], fs["ci_hi"] - fs["win_rate"]]
    ax.barh(y, fs["win_rate"], xerr=xerr, color=color, capsize=3)
    ax.set_yticks(y, [f"{f}  (n={n})" for f, n in zip(fs["faction"], fs["games"], strict=True)])
    ax.invert_yaxis()
    ax.axvline(0.5, color="#888", ls="--", lw=1)
    ax.set_xlim(0, 1)
    ax.set_xlabel("win rate (95% Wilson CI)")
    ax.set_title(title)
    return _fig_to_b64(fig)


def ratings_png(r: pd.DataFrame, title: str, top_n: int | None = None,
                *, color: str = "#2f6f3f") -> str | None:
    if r is None or r.empty:
        return None
    if top_n:
        r = r.head(top_n)
    # Fixed, readable row height.  Plotting every competitor (hundreds of
    # players) produced an 8000+px image: a thin smear in a vast canvas.  Tight
    # margins let the figure height actually track the row count.
    n = len(r)
    fig, ax = plt.subplots(figsize=(8, 0.18 * n + 1.0))
    fig.subplots_adjust(left=0.32, right=0.97, top=0.93, bottom=0.04)
    y = np.arange(n)
    ax.errorbar(r["rating"], y,
                xerr=None if "ci_lo" not in r else [r["rating"] - r["ci_lo"],
                                                    r["ci_hi"] - r["rating"]],
                fmt="o", color=color, capsize=2, ms=3)
    ax.set_yticks(y, [f"{nm}  (n={g})" for nm, g in zip(r["name"], r["games"], strict=True)],
                  fontsize=7)
    ax.invert_yaxis()
    ax.margins(y=0.01)
    ax.set_xlabel("Elo-like rating (Bradley–Terry)")
    ax.set_title(title)
    return _fig_to_b64(fig)


def hazard_png(info: dict, title: str, *, color: str = "#b8693c",
               xlabel: str = "turns played") -> str | None:
    hist = info.get("hist") or {}
    if not hist:
        return None
    turns = sorted(hist)
    counts = [hist[t] for t in turns]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(turns, counts, color=color)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("games")
    ax.set_title(title)
    return _fig_to_b64(fig)


def funnel_png(store: Store, counts: dict, *, color: str = "#5b7f9e",
               title: str = "Coverage funnel") -> str | None:
    stages = [("crawled", counts.get("crawled", 0)),
              ("downloaded", counts.get("downloaded", 0)),
              ("parsed", counts.get("parsed", 0)),
              ("decided", counts.get("decided", 0))]
    if not any(v for _, v in stages):
        return None
    fig, ax = plt.subplots(figsize=(7, 4))
    labels = [s for s, _ in stages]
    vals = [v for _, v in stages]
    ax.bar(labels, vals, color=color)
    for i, v in enumerate(vals):
        ax.text(i, v, str(v), ha="center", va="bottom")
    ax.set_title(title)
    return _fig_to_b64(fig)


def trend_png(df: pd.DataFrame, agg_by: str = "half",
              *, title: str | None = None,
              colors: list[str] | None = None) -> str | None:
    """Faction win rate over time, pooled so the sampling noise is visible.

    A single month carries only ~30-50 games per faction, which is a ±15-18pp
    95 % noise band — a monthly line overstates precision and reads as wild
    swings that are pure noise (measured chi²/dof ≈ 0.7-1.5 against a constant
    rate).  Pool into half-years by default (a full year × 6 factions ≈ 500
    games per point) and draw a binomial 95 % band on every point so a real
    drift can be told from noise.

    ``title``/``colors`` let the Afterlife report give this shared chart its own
    caption and warm palette; both default to the ladder's presentation, so the
    ladder report is unchanged.
    """
    if df.empty:
        return None
    d = df.copy()
    key = "month" if agg_by == "month" else ("half" if agg_by == "half" else "quarter")
    m = d["date"].astype(str).str.slice(0, 7)
    d = d[m.str.fullmatch(r"\d{4}-\d{2}")]
    if d.empty:
        return None
    mm = d["date"].astype(str).str.slice(5, 7).astype(int)
    if key == "half":
        d["bucket"] = d["date"].astype(str).str.slice(0, 4) + "-" + \
            ((mm - 1) // 6).add(1).map({1: "H1", 2: "H2"})
    elif key == "quarter":
        d["bucket"] = d["date"].astype(str).str.slice(0, 4) + "-Q" + \
            ((mm - 1) // 3 + 1).astype(str)
    else:
        d["bucket"] = d["date"].astype(str).str.slice(0, 7)
    rows = []
    for _, r in d.iterrows():
        for fac, won in ((r["winner_faction"], 1), (r["loser_faction"], 0)):
            if fac and fac != "nan" and analytics.is_ladder_faction(fac):
                rows.append((r["bucket"], fac, won))
    if not rows:
        return None
    long = pd.DataFrame(rows, columns=["bucket", "faction", "won"])
    min_n = 5
    agg = long.groupby(["faction", "bucket"])["won"].agg(["sum", "count"]).reset_index()
    agg = agg[agg["count"] >= min_n]
    if agg.empty:
        return None
    buckets = sorted(agg["bucket"].unique())
    fig, ax = plt.subplots(figsize=(9, 4.5))
    palette = colors or plt.rcParams["axes.prop_cycle"].by_key().get("color")
    for i, (fac, g) in enumerate(agg.groupby("faction")):
        g = g.sort_values("bucket")
        xs = [buckets.index(b) for b in g["bucket"]]
        p = g["sum"] / g["count"]
        se = np.sqrt(p * (1 - p) / g["count"])
        ax.errorbar(xs, p.to_numpy(), yerr=1.96 * se.to_numpy(), marker="o", ms=4,
                    lw=1.2, capsize=2, alpha=0.85, label=fac,
                    color=None if palette is None else palette[i % len(palette)])
    ax.axhline(0.5, color="#888", ls="--", lw=1)
    ax.set_ylim(0, 1)
    ax.set_ylabel("win rate (95 % binomial band)")
    ax.set_xlabel(agg_by)
    ax.set_xticks(range(len(buckets)), buckets, rotation=45, ha="right")
    ax.set_title(title or
                 f"Faction win rate over time, pooled by {agg_by} (95 % binomial CI)")
    ax.legend(fontsize=8, ncol=3)
    return _fig_to_b64(fig)


def compare_png(comp: dict) -> str | None:
    """Turn distribution of the two strata on one axis (plan §8 #12)."""
    series = [(src, comp[src]["tempo"].get("hist") or {})
              for src in ("surrender", "leader_death") if src in comp]
    if not any(h for _, h in series):
        return None
    fig, ax = plt.subplots(figsize=(8, 4))
    for src, hist in series:
        if not hist:
            continue
        turns = sorted(hist)
        ax.hist(turns, bins=[*turns, turns[-1] + 1], weights=[hist[t] for t in turns],
                histtype="step", lw=2, label=f"{src} (n={comp[src]['games']})")
    ax.set_xlabel("turns played")
    ax.set_ylabel("games")
    ax.set_title("Surrender vs leader-death: turns played")
    ax.legend()
    return _fig_to_b64(fig)


def _stratum_side(fs: pd.DataFrame) -> pd.DataFrame:
    if fs is None or fs.empty:
        return pd.DataFrame()
    return fs[["faction", "games", "win_rate", "ci_lo", "ci_hi"]].copy()


def _compare_section(store: Store) -> list[str]:
    """Side-by-side surrender vs leader_death, with both stratum ``n`` (plan §8 #12).

    Answers the two questions the plan poses at once: does including the
    reconstructed stratum move the balance picture, and do people surrender the
    games they would have lost anyway (i.e. do the strata agree)?
    """
    comp = analytics.stratum_compare(store)
    sur, ld = comp.get("surrender", {}), comp.get("leader_death", {})
    out = ["<h2>Stratum comparison — surrender vs leader_death (plan §8 #12)</h2>"]
    out.append(
        f"<p>exact <code>surrender</code> n = <b>{sur.get('games', 0)}</b> · "
        f"reconstructed <code>leader_death</code> n = <b>{ld.get('games', 0)}</b>. "
        "The two are never merged: a reconstructed result is never presented as "
        "exact, and a disagreement between the strata is itself a finding about "
        "the reconstruction's validity.</p>")
    rows = []
    for src in ("surrender", "leader_death"):
        t = comp.get(src, {}).get("tempo", {})
        rows.append({"stratum": src, "games": comp.get(src, {}).get("games", 0),
                     "mean_turns": t.get("mean_turns", float("nan")),
                     "median_turns": t.get("median_turns", float("nan"))})
    out.append("<h3>Tempo</h3>")
    out.append(_df_table(pd.DataFrame(rows)))
    b64 = compare_png(comp)
    out.append(_img(b64, "turns by stratum") if b64 else "<p><em>(no data)</em></p>")

    fs_s, fs_l = _stratum_side(sur.get("faction_strength")), \
        _stratum_side(ld.get("faction_strength"))
    out.append("<h3>Faction win rate, per stratum</h3>")
    out.append("<h4>exact (surrender)</h4>" + _df_table(fs_s))
    out.append("<h4>reconstructed (leader_death)</h4>" + _df_table(fs_l))

    if not fs_s.empty and not fs_l.empty:
        merged = fs_s.merge(fs_l, on="faction", how="outer",
                            suffixes=("_surrender", "_leader_death"))
        out.append("<h3>Per-faction delta (reconstructed − exact)</h3>")
        merged["delta_win_rate"] = merged["win_rate_leader_death"] - merged["win_rate_surrender"]
        out.append(_df_table(
            merged[["faction", "games_surrender", "games_leader_death",
                    "win_rate_surrender", "win_rate_leader_death", "delta_win_rate"]]))
    return out


def afterlife_team_png(tb: pd.DataFrame,
                       sb: pd.DataFrame | None = None) -> str | None:
    """Team and (optional) seat win rates as one two-panel figure."""
    if (tb is None or tb.empty) and (sb is None or sb.empty):
        return None
    panels = []
    if tb is not None and not tb.empty:
        panels.append(("team", tb, "team", "team (West/East)", _AL_COLOR_TEAM))
    if sb is not None and not sb.empty:
        panels.append(("seat", sb, "seat", "seat (side number)", _AL_COLOR_SEAT))
    fig, axes = plt.subplots(1, len(panels), figsize=(4.2 * len(panels), 3.2),
                             squeeze=False)
    for ax, (_, d, label_col, xlabel, color) in zip(axes[0], panels, strict=True):
        y = np.arange(len(d))
        xerr = [d["win_rate"] - d["ci_lo"], d["ci_hi"] - d["win_rate"]]
        ax.barh(y, d["win_rate"], xerr=xerr, color=color, capsize=3)
        ax.set_yticks(y, [f"{v}  (n={n})" for v, n in
                          zip(d[label_col], d["games"], strict=True)])
        ax.invert_yaxis()
        ax.axvline(0.5, color="#999", ls="--", lw=1)
        ax.set_xlim(0, 1)
        ax.set_xlabel(xlabel + " win rate")
    fig.suptitle("Afterlife Rated — balance (95% Wilson CI)", y=1.02)
    return _fig_to_b64(fig)


def afterlife_calibration_png(cal: pd.DataFrame) -> str | None:
    """Reliability curve: AfterBot's stated confidence vs the observed rate."""
    if cal is None or cal.empty:
        return None
    fig, ax = plt.subplots(figsize=(5.4, 4.6))
    ax.plot([0.5, 1.0], [0.5, 1.0], color="#999", ls="--", lw=1,
            label="perfect calibration")
    ax.plot(cal["expected"], cal["observed"], marker="o", color=_AL_COLOR_BOT,
            lw=1.6, ms=6, label="AfterBot")
    for _, r in cal.iterrows():
        ax.annotate(f"n={int(r['games'])}", (r["expected"], r["observed"]),
                    textcoords="offset points", xytext=(6, -10), fontsize=7,
                    color="#666")
    ax.set_xlabel("AfterBot confidence in the favourite")
    ax.set_ylabel("observed favourite win rate")
    ax.set_xlim(0.45, 1.02)
    ax.set_ylim(0.45, 1.02)
    ax.set_title("Afterlife Rated — AfterBot calibration")
    ax.legend(fontsize=8, loc="upper left")
    return _fig_to_b64(fig)


def afterlife_ratings_png(r: pd.DataFrame, title: str) -> str | None:
    """Ranked rating dot plot, deliberately *not* the ladder rating chart.

    The ladder chart is a thin per-row errorbar strip; rendering the Afterlife
    leaderboard the same way made it read as a duplicate of the chart directly
    above it on a combined page.  A horizontal lollipop plot with the value
    printed at each dot is a different visual grammar for a different question
    ("who is strong here") and cannot be mistaken for the ladder figure.
    """
    if r is None or r.empty:
        return None
    d = r.head(30).iloc[::-1]          # strongest at the top
    n = len(d)
    fig, ax = plt.subplots(figsize=(7.2, 0.4 * n + 1.2))
    y = np.arange(n)
    ax.hlines(y, 1500, d["rating"], color=_AL_COLOR_DIM, lw=1.2, zorder=1)
    ax.scatter(d["rating"], y, s=42, color=_AL_COLOR_RATE, zorder=2)
    for yi, (rating, games) in enumerate(zip(d["rating"], d["games"], strict=True)):
        ax.annotate(f"{rating:.0f}  ({int(games)}g)", (rating, yi),
                    textcoords="offset points", xytext=(7, -3), fontsize=7,
                    color="#333")
    ax.axvline(1500, color="#999", ls="--", lw=1)
    lo = float(np.nanmin(d["rating"])) - 60
    hi = float(np.nanmax(d["rating"])) + 160
    ax.set_xlim(lo, hi)
    ax.set_yticks(y, list(d["name"]), fontsize=7)
    ax.set_xlabel("Elo-like rating (Bradley–Terry refit, mean ≈ 1500)")
    ax.set_title(title)
    ax.grid(axis="x", color="#eee", lw=.6)
    ax.set_axisbelow(True)
    return _fig_to_b64(fig)


def afterlife_tempo_png(tbs: pd.DataFrame) -> str | None:
    """Turns played per decision stratum (surrender vs leader kill)."""
    if tbs is None or tbs.empty:
        return None
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    x = np.arange(len(tbs))
    ax.bar(x, tbs["mean_turns"], color=_AL_COLOR_TEMPO, width=.55)
    ax.errorbar(x, tbs["mean_turns"],
                yerr=[tbs["mean_turns"] - tbs["p10_turns"],
                      tbs["p90_turns"] - tbs["mean_turns"]],
                fmt="none", ecolor="#555", capsize=4, lw=1)
    ax.set_xticks(x, [f"{s}\n(n={int(n)})" for s, n in
                      zip(tbs["stratum"], tbs["games"], strict=True)])
    ax.set_ylabel("turns played (mean, 10–90%)")
    ax.set_title("Afterlife Rated — tempo by ending type")
    return _fig_to_b64(fig)


def afterlife_ending_trend_png(et: pd.DataFrame) -> str | None:
    """Share of leader-kill (reconstructed) endings over time, with Wilson CI."""
    if et is None or et.empty:
        return None
    fig, ax = plt.subplots(figsize=(7, 3.8))
    x = np.arange(len(et))
    p = et["leader_death_share"]
    ax.errorbar(x, p, yerr=[p - et["ci_lo"], et["ci_hi"] - p],
                marker="o", color=_AL_COLOR_TREND, capsize=3, lw=1.5)
    ax.axhline(0.5, color="#999", ls="--", lw=1)
    ax.set_xticks(x, list(et["bucket"]), rotation=45, ha="right")
    ax.set_ylim(0, 1)
    ax.set_ylabel("share of leader-kill endings")
    ax.set_title("Afterlife Rated — reconstructed ending share over time")
    return _fig_to_b64(fig)


def afterlife_recruit_png(rec: pd.DataFrame) -> str | None:
    """Most-recruited units as a ranked horizontal bar chart."""
    if rec is None or rec.empty:
        return None
    d = rec.iloc[::-1]
    fig, ax = plt.subplots(figsize=(7, 0.32 * len(d) + 1.2))
    y = np.arange(len(d))
    ax.barh(y, d["recruited"], color=_AL_COLOR_RECRUIT)
    ax.set_yticks(y, list(d["unit"]), fontsize=8)
    ax.set_xlabel("recruits")
    ax.set_title("Afterlife Rated — recruit meta")
    return _fig_to_b64(fig)


def afterlife_rating_png(df: pd.DataFrame) -> str | None:
    """Winners' own AfterBot rating minus losers', per game (a histogram)."""
    if df is None or df.empty:
        return None
    wr = pd.to_numeric(df["winner_rating"], errors="coerce")
    lr = pd.to_numeric(df["loser_rating"], errors="coerce")
    d = (wr - lr).dropna()
    if d.empty:
        return None
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.hist(d.to_numpy(), bins=min(21, max(5, int(d.nunique()))),
            color=_AL_COLOR_RATE, edgecolor="white")
    ax.axvline(0, color="#888", ls="--", lw=1)
    ax.set_xlabel("winner's AfterBot rating − loser's")
    ax.set_ylabel("games")
    ax.set_title(_AL_TITLE_PREFIX + "rating gap of the winner")
    return _fig_to_b64(fig)


def _afterlife_section(store: Store, bootstrap: int = 0) -> list[str]:
    """The Afterlife Rated body: team/seat balance, the bot's ratings, the meta.

    Kept separate from :func:`build_report` so the 1v1 ladder report is exactly
    what it always was — the two corpora are different games with different
    decision rules, and one HTML page per corpus keeps their charts and tables
    from being read as one dataset.
    """
    sm = analytics.afterlife_summary(store)
    out = []

    # --- outcome identity --------------------------------------------------
    out.append("<h2>Team &amp; seat balance</h2>")
    tb, sb = sm["team_balance"], sm["seat_balance"]
    b64 = afterlife_team_png(tb, sb)
    out.append(_img(b64, "team and seat balance") if b64
               else "<p><em>(no data)</em></p>")
    out += ["<h3>Team (West/East)</h3>", _df_table(tb),
            "<h3>Seat (side number — first-move effect)</h3>",
            "<p>A seat advantage would show as one side number winning more "
            "often regardless of team; a team advantage would show in the team "
            "table above. They answer different questions.</p>",
            _df_table(sb)]

    # --- faction balance ---------------------------------------------------
    out.append("<h2>Faction balance</h2>")
    out.append(
        "<p>Each human fights <em>copies of the opponent's army</em>: side 2 "
        "(after the East human) fields copies of side 3's units against side 1, "
        "and side 4 the reverse. The columns below are the two <b>human</b> "
        "players' factions. The scenario's AI sides carry no faction of their "
        "own — their stored faction is a random assignment with no bearing on "
        "play (it matches neither the human they mirror nor their opponent in "
        "any of 83 022 games), so no per-AI statistic is reported.</p>")
    fs = sm["faction_strength"]
    b64 = faction_bars_png(fs, title="Afterlife Rated — human-side win rate",
                           color=_AL_COLOR_FACTION)
    out.append(_img(b64, "afterlife faction strength") if b64
               else "<p><em>(no data)</em></p>")
    out.append(_df_table(fs))
    if sm["unknown_factions"]:
        out.append(
            '<div class="warn">⚠ ' f'{sm["unknown_factions"]} human sides carry a '
            "faction name the analytics do not recognise (an era prefix such as "
            "<code>Afterlife Undead</code>, from a store decided by an older "
            "build). Those sides are excluded above; re-run <code>wstats decide"
            "</code> to normalise them.</div>")

    out.append("<h3>Faction ratings (Bradley–Terry refit)</h3>")
    out.append(
        "<p>The same decided games fit as a Bradley–Terry strength per faction "
        "— the pooled win rate above answers \"does this faction beat the "
        "field\", the refit answers \"how strongly\", with the field's mean "
        "pinned near 1500. It is the ladder report's faction-ratings chart, on "
        "this corpus.</p>")
    fr = sm["faction_ratings"]
    b64 = ratings_png(fr, _AL_TITLE_PREFIX + "faction ratings (Bradley–Terry)",
                      color=_AL_COLOR_FACTION)
    out.append(_img(b64, "afterlife faction ratings") if b64
               else "<p><em>(no data)</em></p>")
    out.append(_df_table(fr))

    out.append("<h3>Matchup matrix — P(row beats column)</h3>")
    out.append(
        "<p>Which human faction beats which, head to head. A cell is the share "
        "of games where the row faction won over the column faction, pooled "
        "over both seats; grey cells carry fewer than "
        f"{MIN_CELL_N} games and are not worth reading. The diagonal is a "
        "faction against itself and is left empty.</p>")
    mm = sm["matchup_matrix"]
    b64 = heatmap_png(mm, cmap=_AL_COLOR_MATCHUP,
                      title=_AL_TITLE_PREFIX + "faction matchup matrix")
    out.append(_img(b64, "afterlife matchup matrix") if b64
               else "<p><em>(no data)</em></p>")
    if mm.get("p") is not None and not mm["p"].empty:
        out.append(_df_table(_matchup_table(mm)))

    out.append("<h3>How the copies are wired</h3>")
    out.append("<p>The scenario fixes the pairing; it is not an emergent "
               "property of the games.</p>")
    out.append(_df_table(sm["copy_source"]))

    # --- faction balance over time -----------------------------------------
    out.append("<h2>Faction win rate over time</h2>")
    out.append(
        "<p>Faction balance drift across the corpus, pooled by half-year so the "
        "sampling noise is visible, with a 95&nbsp;% binomial band on every "
        "point. (The ladder report's faction-trend chart, on this corpus.)</p>")
    df = analytics.load_afterlife(store, "rated")
    b64 = trend_png(df, title=_AL_TITLE_PREFIX +
                    "faction win rate over time (95 % binomial CI)",
                    colors=_AL_FACTION_COLORS)
    out.append(_img(b64, "afterlife faction trend") if b64
               else "<p><em>(no data)</em></p>")

    # --- the bot's ratings -------------------------------------------------
    out.append("<h2>AfterBot's own ratings</h2>")
    ag = sm["rating_agreement"]
    out.append(
        "<p>AfterBot announces both players' ratings before the game — an "
        "independent, third-party label we can score without fitting anything. "
        f"Over <b>{ag['games']}</b> games, the higher-rated player won "
        f"<b>{ag['hit_rate']:.1%}</b> of the time (mean Elo-expected "
        f"{ag['mean_expected']:.1%}, mean rating gap {ag['mean_rating_diff']:+.0f}); "
        f"Brier score <b>{ag['brier']:.3f}</b> (0 = perfect).</p>")
    cal = sm["calibration"]
    b64 = afterlife_calibration_png(cal)
    out.append("<h3>Calibration — does the bot know how sure it should be?</h3>")
    out.append("<p>A well-calibrated rating lies on the diagonal: when the bot "
               "is 90% confident, the favourite should win ~90% of the time. "
               "Points below the diagonal mean over-confidence.</p>")
    out.append(_img(b64, "AfterBot calibration") if b64
               else "<p><em>(no data)</em></p>")
    out.append(_df_table(cal))
    b64 = afterlife_rating_png(analytics.load_afterlife(store, "rated"))
    out.append("<h3>Rating gap of the winner</h3>")
    out.append(_img(b64, "rating gap") if b64 else "<p><em>(no data)</em></p>")

    rv = sm["refit_vs_bot"]
    r = sm["ratings"]
    out.append("<h3>Our refit vs the bot's numbers</h3>")
    sp = rv.get("spearman", float("nan"))
    sp_txt = ("n/a" if sp != sp else f"{sp:+.2f}")
    out.append(
        "<p>An independent Bradley–Terry refit of the same games, correlated "
        "with the players' mean AfterBot rating over the "
        f"<b>{rv['players']}</b> competitors with enough games: Spearman "
        f"<b>{sp_txt}</b>. Two unrelated rating systems agreeing this well is "
        "mutual validation; a weak correlation would point at one of them.</p>")
    out.append("<h3>Player ratings (Bradley–Terry refit)</h3>")
    out.append(f"<p>Handles are case-folded (<code>Cremember</code> = "
               f"<code>cremember</code>) and a competitor needs "
               f"<b>≥ {analytics.RATING_MIN_GAMES}</b> decided games to be "
               "listed, so a lucky debut does not top the table.</p>")
    out.append(
        "<p><b>How the rating is built — and why a thin record cannot lead.</b> "
        "The strength is fitted by a <em>penalised</em> Bradley–Terry model: "
        "every competitor starts at the field average and each game pulls the "
        "estimate, so the gap between two ratings is the fitted log-odds they "
        "beat each other. A perfect record has <em>no</em> unpenalised "
        "maximum-likelihood estimate (the likelihood keeps rising as the "
        "strength goes to infinity), which is why an earlier version could put "
        "a 3–0 player above a 1207-game veteran. The ridge term (equivalent to "
        f"≈{analytics.BT_PRIOR_GAMES:.0f} pseudo-games at the field mean) shrinks "
        "every record toward the centre in proportion to how little evidence "
        "it carries: a 3-game player lands near 1500 with a wide interval and a "
        "long record keeps its rating. The published interval is the fit's own "
        "95&nbsp;% standard error, so a rating that rests on three games is "
        "visibly uncertain rather than silently first.</p>")
    b64 = afterlife_ratings_png(r, "Afterlife Rated — player ratings (refit)")
    out.append(_img(b64, "afterlife ratings") if b64
               else "<p><em>(no data)</em></p>")
    out.append(_df_table(_ratings_table(r) if r is not None else None,
                         float_fmt="{:.0f}"))

    # --- tempo, endings, coverage -----------------------------------------
    out.append("<h2>Tempo and endings</h2>")
    tbs, et = sm["tempo_by_stratum"], sm["ending_trend"]
    out.append("<h3>Turns played (all decided games)</h3>")
    out.append("<p>The full distribution of game length — does a typical game "
               "run to a characteristic turn? The ladder report's turns histogram, "
               "on this corpus.</p>")
    b64 = hazard_png(sm["tempo"], _AL_TITLE_PREFIX + "turns played",
                     color=_AL_COLOR_TEMPO)
    out.append(_img(b64, "turns played") if b64
               else "<p><em>(no data)</em></p>")
    out.append("<h3>By ending type</h3>")
    b64 = afterlife_tempo_png(tbs)
    out.append("<p>Do surrender endings differ from leader-kill endings? A "
               "large gap would mean the two strata are different populations "
               "and their rates must not be pooled.</p>")
    out.append(_img(b64, "turns by stratum") if b64
               else "<p><em>(no data)</em></p>")
    out.append(_df_table(tbs))
    b64 = afterlife_ending_trend_png(et)
    out.append("<h3>Ending mix over time</h3>")
    out.append("<p>The reconstructed (leader-kill) share over time — a rise "
               "means the corpus is leaning more on the high-confidence "
               "reconstruction.</p>")
    out.append(_img(b64, "ending mix over time") if b64
               else "<p><em>(no data)</em></p>")
    out.append(_df_table(et))

    # --- recruit meta ------------------------------------------------------
    out.append("<h2>Recruit meta</h2>")
    rec, recf = sm["recruits"], sm["recruits_by_faction"]
    b64 = afterlife_recruit_png(rec)
    out.append("<h3>Most-recruited units (all factions pooled)</h3>")
    out.append(_img(b64, "recruit meta") if b64
               else "<p><em>(no data)</em></p>")
    out.append(_df_table(rec))
    out.append("<h3>Staple units per faction</h3>")
    out.append("<p>Pooling every recruit hides what makes a faction distinct; "
               "grouping by the recruiting side restores it.</p>")
    out.append(_df_table(recf))

    # --- coverage ----------------------------------------------------------
    out.append("<h2>Coverage / data quality</h2>")
    out.append("<p>Every decided and undecided game, so an unrated or "
               "undecidable lobby is never silently folded into the picture "
               "above.</p>")
    out.append(_df_table(sm["coverage"]))
    b64 = funnel_png(store, afterlife_counts(store), color=_AL_COLOR_TEAM,
                     title=_AL_TITLE_PREFIX + "coverage funnel")
    out.append(_img(b64, "Afterlife coverage funnel") if b64
               else "<p><em>(no data)</em></p>")
    return out


def _ratings_table(r: pd.DataFrame, top: int = 50) -> pd.DataFrame:
    """A leaderboard a reader can sanity-check: rating, its 95 % interval, games.

    Showing the interval beside the rank is the point — a 3-game player is
    allowed on the board, but their interval says the ranking is not yet
    meaningful.  The median interval width is repeated in the header prose.
    """
    if r is None or r.empty:
        return pd.DataFrame()
    head = ["name", "rating", "ci_lo", "ci_hi", "games"]
    cols = [c for c in head if c in r.columns]
    d = r.head(top)[cols].copy()
    if {"ci_lo", "ci_hi"} <= set(d.columns):
        d = d.rename(columns={"ci_lo": "ci_lo_95", "ci_hi": "ci_hi_95"})
    return d


def _matchup_table(mm: dict) -> pd.DataFrame:
    """The matchup matrix as a long table (row faction, opponent, P, n, CI).

    ``_df_table``/``heatmap_png`` render the matrix as a grid; a long table is
    the accessible, sortable companion (a reader can scan one row per pairing
    instead of reading a colour), and it carries the per-cell CI the grid only
    implies.
    """
    p, n = mm.get("p"), mm.get("n")
    if p is None or p.empty:
        return pd.DataFrame()
    lo, hi = mm.get("lo"), mm.get("hi")
    rows = []
    for a in p.index:
        for b in p.columns:
            if a == b or pd.isna(p.loc[a, b]):
                continue
            rows.append({
                "row_faction": a, "column_faction": b,
                "p_row_wins": float(p.loc[a, b]),
                "n": int(n.loc[a, b]) if n is not None and not pd.isna(n.loc[a, b]) else 0,
                "ci_lo": float(lo.loc[a, b]) if lo is not None else float("nan"),
                "ci_hi": float(hi.loc[a, b]) if hi is not None else float("nan"),
            })
    df = pd.DataFrame(rows)
    return df.sort_values(["row_faction", "column_faction"]).reset_index(drop=True)


def _df_table(df: pd.DataFrame, float_fmt: str = "{:.3f}") -> str:
    if df is None or df.empty:
        return "<p><em>(no data)</em></p>"
    d = df.copy()
    for c in d.columns:
        if pd.api.types.is_float_dtype(d[c]):
            d[c] = d[c].map(lambda v: "" if pd.isna(v) else float_fmt.format(v))
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in d.columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in row) + "</tr>"
        for row in d.itertuples(index=False))
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _stratum_badge(store: Store) -> str:
    cov = analytics.coverage(store)
    by_stratum = cov.groupby("stratum")["n"].sum().sort_values(ascending=False)
    bits = [f"{name}: {int(n)}" for name, n in by_stratum.items()]
    mix = " · ".join(bits)
    return f'<div class="strata">stratum mix — {html.escape(mix)}</div>'


def build_report(
    store: Store,
    out_dir: str | Path,
    *,
    source: str = "all",
    bootstrap: int = 0,
    counts: dict | None = None,
    compare: bool = False,
    title: str = "WesnothStats 2.0",
) -> Path:
    """Render the ladder HTML report and return its path.

    This is the 1v1 ladder report only.  The Afterlife corpus had its own
    section here for one session; it is now :func:`build_afterlife_report`,
    because a section under the ladder charts made two different games read as
    one dataset.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    counts = counts or {}

    df = analytics.load_decided(store, source)
    mm = analytics.matchup_matrix(df) if not df.empty else {}
    fs = analytics.faction_strength(df) if not df.empty else pd.DataFrame()
    fr = analytics.ratings(df, by="faction", bootstrap=bootstrap) if not df.empty else pd.DataFrame()
    # A leaderboard needs a games gate, or 2-game players top it by luck; the
    # chart is also capped so the image stays readable rather than a 8000px strip.
    pr = (analytics.ratings(df, by="player", bootstrap=bootstrap, min_games=5)
          if not df.empty else pd.DataFrame())
    tinfo = analytics.tempo(df) if not df.empty else {}
    cov = analytics.coverage(store)

    charts = [
        ("Matchup matrix", heatmap_png(mm)),
        ("Faction strength", faction_bars_png(fs)),
        ("Faction ratings", ratings_png(fr, "Faction ratings (Bradley–Terry)")),
        ("Player ratings", ratings_png(pr, "Player ratings (Bradley–Terry), top 40 by rating",
                                       top_n=40)),
        ("Tempo / surrender turns", hazard_png(tinfo, "Turns played")),
        ("Coverage funnel", funnel_png(store, counts)),
        ("Faction trend", trend_png(df)),
    ]
    body = [
        f"<h1>{html.escape(title)}</h1>",
        f"<p>Decided games: <b>{len(df)}</b> "
        f"(view: <code>{html.escape(source)}</code>).</p>",
        _stratum_badge(store),
    ]
    font = _configure_fonts()
    if font is None and _has_cjk(df):
        # The corpus carries CJK player handles but matplotlib has no CJK font:
        # those names will render as tofu boxes in every chart.  Say so in the
        # report rather than falling back silently.
        body.append(
            '<div class="warn">⚠ No CJK-capable font found — CJK player names in '
            f'the charts render as empty boxes. Install one ({html.escape(_CJK_DOWNLOAD)}) '
            "and regenerate the report.</div>")
    for heading, b64 in charts:
        body.append(f"<h2>{html.escape(heading)}</h2>")
        body.append(_img(b64, heading) if b64 else "<p><em>(no data)</em></p>")
    body += [
        "<h2>Faction strength</h2>", _df_table(fs),
        "<h2>Coverage / data quality</h2>", _df_table(cov),
        "<h2>Faction ratings</h2>", _df_table(fr),
        "<h2>Player ratings (n ≥ 5 games)</h2>",
        _df_table(_ratings_table(pr), float_fmt="{:.0f}"),
    ]
    if compare:
        body += _compare_section(store)

    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
 body {{ font: 15px/1.5 system-ui, sans-serif; max-width: 60rem; margin: 2rem auto;
        padding: 0 1rem; color: #222; }}
 img {{ max-width: 100%; height: auto; margin: .5rem 0 1.5rem; }}
 table {{ border-collapse: collapse; margin: 1rem 0; font-size: 13px; }}
 th, td {{ border: 1px solid #ccc; padding: 2px 6px; text-align: right; }}
 th:first-child, td:first-child {{ text-align: left; }}
 .strata {{ background: #fff3cd; border: 1px solid #ffe69c; padding: .5rem .75rem;
           border-radius: 6px; }}
 .warn {{ background: #f8d7da; border: 1px solid #f5c2c7; padding: .5rem .75rem;
         border-radius: 6px; margin: .5rem 0; }}
 h2 {{ margin-top: 2rem; border-bottom: 1px solid #eee; }}
</style></head>
<body>
{chr(10).join(body)}
<hr><p><small>Generated by WesnothStats 2.0. Surrender stratum = exact;
leader-death stratum = high-confidence reconstruction.</small></p>
</body></html>"""
    path = out / "index.html"
    path.write_text(doc, encoding="utf-8")
    return path


def afterlife_counts(store: Store) -> dict:
    """Coverage-funnel counts for the Afterlife corpus (kind = afterlife_*)."""
    con = store.connect()
    try:
        by_kind = dict(con.execute(
            "SELECT COALESCE(NULLIF(kind,''),'(none)'), COUNT(*) FROM games "
            "WHERE COALESCE(NULLIF(kind,''),'') IN "
            + analytics._AFTERLIFE_KINDS + " GROUP BY 1").fetchall())
        decided = con.execute(
            "SELECT COUNT(*) FROM games WHERE decided AND TRY_CAST(decided AS BOOLEAN) "
            "AND COALESCE(NULLIF(kind,''),'') IN "
            + analytics._AFTERLIFE_KINDS).fetchone()[0]
    finally:
        con.close()
    total = sum(by_kind.values())
    return {"crawled": total, "downloaded": total,
            "parsed": total, "decided": int(decided)}


def build_afterlife_report(store: Store, out_dir: str | Path, *,
                           bootstrap: int = 0,
                           title: str = "WesnothStats 2.0 — Afterlife Rated (AfterBot)") -> Path:
    """Render the Afterlife Rated report as its own self-contained HTML file.

    The Afterlife corpus is a different game (2 humans + AI copy-waves) decided
    by a different rule, so it gets its own page and its own chart palette.
    Writing a separate ``afterlife.html`` is what keeps the ladder report from
    growing a second, differently-styled set of charts under its own — the two
    corpora are never one dataset and are never one page.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if not store.games_dir.exists() or not any(store.games_dir.glob("*.parquet")):
        raise FileNotFoundError(f"no game shards under {store.games_dir}")

    sm = analytics.afterlife_summary(store)
    rated = analytics.load_afterlife(store, "rated")

    body = [
        f"<h1>{html.escape(title)}</h1>",
        '<p class="lead">A <b>1v1</b> Afterlife scenario between two humans '
        '(side 1 West, side 3 East), hosted and rated by the <b>AfterBot</b> '
        'bot. Each human faces the <em>other player&rsquo;s</em> army as AI-driven '
        'copy waves (sides 2 &amp; 4), not the other player directly. It is a '
        'separate corpus from the ladder and is decided by its own rule; this '
        'report is independent of the ladder report.</p>',
        f'<p>Decided rated games: <b>{sm["rated_games"]}</b> '
        f'(all decided Afterlife games: {sm["all_decided"]}).</p>',
    ]

    font = _configure_fonts()
    if font is None and _has_cjk(rated):
        body.append(
            '<div class="warn">⚠ No CJK-capable font found — CJK player names in '
            f'the charts render as empty boxes. Install one '
            f'({html.escape(_CJK_DOWNLOAD)}) and regenerate the report.</div>')

    body += _afterlife_section(store, bootstrap=bootstrap)

    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
 body {{ font: 15px/1.55 system-ui, sans-serif; max-width: 62rem; margin: 2rem auto;
        padding: 0 1rem; color: #2a2233; background: #fbf9fc; }}
 .lead {{ border-left: 4px solid #6b4f9e; padding-left: .8rem; color: #4a4356; }}
 h1 {{ color: #4a3568; border-bottom: 2px solid #6b4f9e; padding-bottom: .3rem; }}
 h2 {{ margin-top: 2.4rem; color: #4a3568; border-bottom: 1px solid #e2d9ee; }}
 h3 {{ color: #6b4f9e; margin-top: 1.6rem; }}
 img {{ max-width: 100%; height: auto; margin: .6rem 0 1.4rem;
       background: #fff; border: 1px solid #ece6f3; border-radius: 6px;
       padding: .4rem; }}
 table {{ border-collapse: collapse; margin: 1rem 0; font-size: 13px;
         background: #fff; }}
 th, td {{ border: 1px solid #ddd2e5; padding: 3px 8px; text-align: right; }}
 th {{ background: #f1ecf7; color: #4a3568; }}
 th:first-child, td:first-child {{ text-align: left; }}
 .warn {{ background: #f8d7da; border: 1px solid #f5c2c7; padding: .5rem .75rem;
         border-radius: 6px; margin: .5rem 0; }}
</style></head>
<body>
{chr(10).join(body)}
<hr><p><small>Generated by WesnothStats 2.0 — Afterlife Rated corpus.
Surrender stratum = exact; leader-kill stratum = high-confidence reconstruction.</small></p>
</body></html>"""
    path = out / "afterlife.html"
    path.write_text(doc, encoding="utf-8")
    return path
