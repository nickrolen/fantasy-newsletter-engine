"""MV1: the made-up league's money (League > Money), the same four made-up
teams as tests/hub_v2_league_fixture.py. No real name anywhere.

A toy season simulation with the REAL payouts (modules/money.table): each
iteration draws a regular-season finish (a Plackett-Luce draw on made-up
strengths), its bracket (1 v 4, 2 v 3, the final) and its Cup, and the
dollars every pot pays. The block is the engine's own: title_odds_run.
ledger_block over a stand-in pass (season_sim.ledger and the stand-in's
races_exact), so every check the nightly makes is made here too.

    latest(state="alive"|"regular_decided"|"semis_decided") -> a title-odds
        run's payload (output/title_odds_latest.json) with its "ledger"
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np

MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
STRENGTH = {"Marcus": 0.9, "Tyler": 0.7, "Dana": 0.2, "Jordan": 0.0}
N = 2000
# the decided states: the regular-season finish, and the semifinals' winners
ORDER = ["Tyler", "Marcus", "Dana", "Jordan"]
SEMI_WINNERS = ("Tyler", "Dana")                  # 1 v 4: Tyler; 2 v 3: Dana (Marcus lost his semi)


def _pass(state: str, seed: int = 7):
    from modules import money, season_sim as ss
    rng = np.random.default_rng(seed)
    t = money.table("2026-27")
    rs, po = t["regular_season"], t["playoffs"]
    s = np.array([STRENGTH[m] for m in MGRS])
    reg = np.zeros((N, 4), dtype=int)
    if state == "alive":
        g = s[None, :] + rng.gumbel(size=(N, 4))
        reg[:] = np.argsort(-g, axis=1)
    else:
        reg[:] = [MGRS.index(m) for m in ORDER]

    def beats(a, b):
        return rng.random(N) < 1.0 / (1.0 + np.exp(-(s[a] - s[b]) * 1.5))
    idx = np.arange(N)
    one, two, three, four = (reg[:, k] for k in range(4))
    w1 = beats(one, four)
    w2 = beats(two, three)
    if state == "semis_decided":
        w1 = one == MGRS.index(SEMI_WINNERS[0])
        w2 = two == MGRS.index(SEMI_WINNERS[1])
    sw = np.stack([np.where(w1, one, four), np.where(w2, two, three)], axis=1)
    sl = np.stack([np.where(w1, four, one), np.where(w2, three, two)], axis=1)
    fw = beats(sw[:, 0], sw[:, 1])
    champ = np.where(fw, sw[:, 0], sw[:, 1])
    runner = np.where(fw, sw[:, 1], sw[:, 0])
    pf = np.stack([champ, runner, sl[:, 0], sl[:, 1]], axis=1)
    cup = np.argsort(-(s[None, :] * 0.5 + rng.gumbel(size=(N, 4))), axis=1)
    dollars = np.zeros((N, 4))
    for k in range(4):
        dollars[idx, reg[:, k]] += rs[str(k + 1)]
    dollars[idx, champ] += po["champion"]
    dollars[idx, runner] += po["runner_up"]
    for j in range(2):
        dollars[idx, sl[:, j]] += po["semifinal_loser"]
    wins = np.sort(rng.binomial(15, 0.5, size=(N, 4)), axis=1)[:, ::-1]
    W = np.zeros((N, 4))
    for k in range(4):
        W[idx, reg[:, k]] = wins[:, k]
    if state != "alive":                           # a decided season: one record
        W[:] = [{"Tyler": 11, "Marcus": 9, "Dana": 6, "Jordan": 4}[m] for m in MGRS]
    sp = SimpleNamespace(through="cup", num_simulations=N, managers=list(MGRS), dollars=dollars,
                         reg_finish=reg, semi_losers=sl, playoff_finish=pf, cup_finish=cup,
                         remaining_pairs=[("Marcus", "Tyler")] if state == "alive" else [("x", "y")])
    ex = {m: {"title": "alive", "league_pot": "alive", "playoff_champion": "alive", "playoff_pot": "alive",
              "cup_champion": "alive"} for m in MGRS}
    if state != "alive":
        for i, m in enumerate(ORDER):
            ex[m]["title"] = "clinched" if i == 0 else "eliminated"
            ex[m]["league_pot"] = "safe" if i < 2 else "will_pay"
    if state == "semis_decided":
        for m in MGRS:
            won = m in SEMI_WINNERS
            ex[m]["playoff_pot"] = "safe" if won else "will_pay"
            if not won:
                ex[m]["playoff_champion"] = "eliminated"
    sp.ledger = lambda: ss.ledger(sp)
    sp.exact = lambda: ex
    return sp, W


def latest(state: str = "alive") -> dict:
    """A made-up title-odds run (output/title_odds_latest.json's shape, the
    keys League > Money reads) with the engine's own ledger block."""
    from modules import title_odds_run as tor
    sp, W = _pass(state)
    blk = tor.ledger_block(sp)
    if blk is None or blk.get("error"):
        raise AssertionError(f"the made-up ledger failed: {blk}")
    fin = {m: {str(k + 1): float((sp.reg_finish[:, k] == j).mean() * 100.0) for k in range(4)}
           for j, m in enumerate(MGRS)}
    er = {m: [float(W[:, j].mean()), float(15 - W[:, j].mean()), 0.0] for j, m in enumerate(MGRS)}
    return {"schema": 1, "kind": "nightly", "as_of": "2026-11-26T00:05:40-08:00", "num_simulations": N,
            "through": "cup", "finish_distribution": fin, "expected_record": er, "ledger": blk,
            "in_progress": {}}
