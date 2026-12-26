"""VTY2: payload["v2"]["worth"] of the made-up league (tests/test_hub_v2.synth_payload), made by the real
hub_v2/worth.block from made-up numbers in team_value.compute's shape: every rostered player and the free
agent, for every manager, over Market's made-up ranges. No league data."""
import zlib

MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
FA = "Free Guy"
FA_ROS = {"Marcus": 40.0, "Tyler": 31.0, "Dana": 22.0, "Jordan": 13.0}
OWN_ROS = {0: 152.4, 1: -18.6, 2: 47.2, 3: -63.4, 4: 88.3}     # by roster index; 4 is the IL slot
NOISE = {"value": 20.0, "edge": 6.0}
PRICE = 0.02


def ranges():
    import hub_v2_market_fixture as MF
    from modules.hub_v2 import ranges as rg
    return rg.ranges(MF.WEEKS[9][0], 9, MF.WEEKS)


def _wob(*parts) -> float:
    """A steady made-up number in [-1, 1) for these words."""
    return zlib.crc32("|".join(parts).encode()) % 2000 / 1000.0 - 1.0


def computed(rosters: dict, rl=None) -> dict:
    """compute()'s "worth": {"ranges", "noise", "stale", "owner", "error"}."""
    rl = ranges() if rl is None else rl
    owner = {p["name"]: m for m in rosters for p in rosters[m]["players"]}
    last = max(len(r.weeks) for r in rl) if rl else 1
    out = {}
    for r in rl:
        part = len(r.weeks) / last
        out[r.key] = {m: {} for m in rosters}
        for m in rosters:
            for own, rb in rosters.items():
                for j, p in enumerate(rb["players"]):
                    n = p["name"]
                    base = OWN_ROS.get(j, -30.0 - 7.0 * j)
                    pts = part * (base if m == own else base + 30.0 * _wob(m, n))
                    out[r.key][m][n] = {"pts": pts, "wk": {w: pts / len(r.weeks) for w in r.weeks},
                                        "gross": 300.0 * part + pts, "vs": FA, "from": "2026-12-04" if p["in_il"] else None,
                                        "kind": "own" if m == own and not p["in_il"] else "roster"}
            pts = part * FA_ROS.get(m, 10.0)
            out[r.key][m][FA] = {"pts": pts, "wk": {w: pts / len(r.weeks) for w in r.weeks}, "gross": 120.0 * part + pts,
                                 "vs": rosters[m]["players"][3]["name"] if len(rosters[m]["players"]) > 3 else None,
                                 "kind": "fa", "from": None}
    return {"ranges": out, "noise": {r.key: dict(NOISE) for r in rl}, "stale": {}, "owner": owner, "error": None}


def prices(managers):
    return {m: {w: ("title", PRICE) for w in range(1, 16)} for m in managers}, None


def block(rosters: dict, managers=None, names=()) -> dict:
    from modules.hub_v2 import worth
    managers = list(managers or rosters)
    rl = ranges()
    return worth.block({"worth": computed(rosters, rl), "fa_error": None}, prices(managers), rl, managers, names)
