"""Nick 12-11: Matchups > Absences said "1 start lost" for Luka on a night all ten of
Nick's starters played. A missed game he'd have started is a what-if: the row now
names who he'd have started over, and says "his seat went empty" only when nobody
would have sat (team_stats.who_it_cost's over / empty)."""
from types import SimpleNamespace as NS

from modules import team_stats as ts
from modules.hub_v2 import box_parts as bp

POS = {"G": frozenset({"PG", "SG"}), "F": frozenset({"SF", "PF"}), "C": frozenset({"C", "PF"})}


def _row(player, pos, fp, *, starter=True, out=False):
    return NS(player=player, positions=POS[pos], fp=fp, starter=starter and not out, il=False,
              had_game=True, appeared=not out, is_injured=out, slot="BN" if out else "UTIL", date="2026-12-10")


def test_the_wording():
    assert bp.started_text({"starts_lost": 0}, 1) == ""
    assert bp.started_text({"starts_lost": 1, "over": ["Domantas Sabonis"], "empty": 0}, 1) == \
        "would have started over Domantas Sabonis"
    assert bp.started_text({"starts_lost": 1, "over": [], "empty": 1}, 1) == "his seat went empty"
    assert bp.started_text({"starts_lost": 5, "over": [], "empty": 5}, 5) == "his seat went empty 5 times"
    assert bp.started_text({"starts_lost": 2, "over": ["Pascal Siakam"], "empty": 1}, 2) == \
        "would have started over Pascal Siakam once, his seat went empty once"
    assert bp.started_text({"starts_lost": 1, "over": ["A"], "empty": 0}, 2) == "would have started over A once"


def test_who_it_cost_names_the_starter_he_would_have_sat():
    # ten who played (the weakest a forward at 20) and a missed guard valued at 56
    played = [_row(f"G{i}", "G", 30 + i) for i in range(4)] + [_row(f"F{i}", "F", 25 + i) for i in range(3)] \
        + [_row("Weak F", "F", 20.0)] + [_row(f"C{i}", "C", 40 + i) for i in range(2)]
    rows = played + [_row("Star G", "G", 0.0, out=True)]
    det = {"lost": [("Star G", 56.0, "season average", True)], "il": [], "unvalued": []}
    cost = ts.who_it_cost([("2026-12-10", None, det)], {"2026-12-10": rows})
    e = cost["Star G"]
    tot0, _s0 = ts.best_lineup([(("P", r.player), r.positions, r.fp) for r in played])
    assert e["empty"] == 0 and len(e["over"]) == 1
    sat = e["over"][0]
    assert abs(e["points"] - (56.0 - next(r.fp for r in played if r.player == sat))) < 1e-9


def test_an_open_seat_is_said_as_empty():
    played = [_row(f"G{i}", "G", 30 + i) for i in range(3)] + [_row(f"C{i}", "C", 40 + i) for i in range(2)]
    rows = played + [_row("Star G", "G", 0.0, out=True)]
    det = {"lost": [("Star G", 56.0, "season average", True)], "il": [], "unvalued": []}
    e = ts.who_it_cost([("2026-12-10", None, det)], {"2026-12-10": rows})["Star G"]
    assert e["over"] == [] and e["empty"] == 1 and abs(e["points"] - 56.0) < 1e-9
