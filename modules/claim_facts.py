"""
What a sentence SAYS about its numbers, against the week's report (FX5, bug
hunt C8). claim_check traces every number to a source; it can't see that
"Nick beat Hayden by 43.7" has the winner backwards, because 43.7 is there.

facts(report, previous) reads the week once: scores, who played whom, records,
places, streaks, whose player, and every number all four managers have.
check(...) returns (findings, unchecked):

  contradicts_report   the report says otherwise. Checked, sentence by
                       sentence: who won and by how much; a team's score; a
                       player's points and their day; "Garrett's <player>";
                       a W-L; "alone in first", "tied for first"; a running
                       win or loss streak; "the best of the four"; above or
                       below projection; a trade nobody made.
  unchecked            sentences that say something of that kind (or name a
                       return or a title) that this can't settle: another
                       week, another season, an injury's timetable. They go
                       to Nick to read, and are not findings.

It says nothing when it can't tell. Everything else in a sentence is opinion
or is not checked, and check_draft's words say so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from . import claim_check as cc

KIND = "contradicts_report"

# the sentence is about another time, or about what might happen
ANOTHER_TIME = re.compile(
    r"\b(?:last week|(?:a|one|two|three|four|\d+) weeks? ago|last (?:season|year|month|time|meeting|issue)|weeks? \d+|"
    r"week-\d+|season series|all-time|head-to-head|succession|rattled off|matchup|meetings?|(?:19|20)\d\d(?:-\d\d)?|earlier|previous(?:ly)?|"
    r"would|could|should|might|may|if|unless|since|until|career|playoffs?|semifinals?|finals?|bracket|cup|"
    r"never|ever|no longer|arrived|came in|held|sat|stood|expected|project(?:ed|s)|favou?red|favou?rite|underdog|lays|needs?|needed|next|will|had|began|"
    r"begin|start(?:ed|s) the week|entered|entering|carried)\b")
THEN = re.compile(r"\b(?:last|ago|earlier|previous(?:ly)?|former(?:ly)?|until|before|weeks? \d+|(?:19|20)\d\d)\b")
NUM = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
ORD = r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|1st|2nd|3rd|\dth)"
WORDS = {"one": 1, **cc.WORD_NUMS}
ORDS = {"first": 1, "last": 4, **cc.ORDINAL_WORDS}

BEAT = re.compile(r"^\s*(?:also |just |narrowly |then |and )?(?:beats?|beating|defeat(?:ed|s|ing)|topp(?:ed|ing)|"
                  r"edg(?:ed|ing)|downed|def\.?|outlast(?:ed|ing)|rout(?:ed|ing)|took down|knock(?:ed|ing) off|"
                  r"got past|held off)\s+$")
_THEN = r"(?:(?! and | but |\bgames?\b|\bstarts?\b|;).){0,40}?"
WON_OVER = re.compile(r"^(?:'s)?\s" + _THEN + r"\b(?:won|wins?|victory)\b" + _THEN + r"\b(?:over|against)\s+$")
LOST_TO = re.compile(r"^(?:'s)?\s" + _THEN + r"\b(?:lost|loses|loss|fell|falls)\b" + _THEN + r"\bto\s+$")
CARD_LINE = re.compile(r"\|\s*(lost to|won vs\.?|beat)\s+")
OBJECT = re.compile(r"\b(?:vs\.?|beats?|beating|defeat\w*|topp\w+|edg\w+|rout\w+|over|to|against|from|than|only|behind|def\.?)\s+$")
PRONOUN = re.compile(r"\b(?:he|him|his|himself)\b")
BY = re.compile(r"\b(won|wins?|beats?|beating|defeat(?:ed|s|ing)|topped|edged|routed|victory|lost|loses|loss|fell)\b"
                r"((?:(?!project)[^.;:]){0,60}?)\bby\s+(\d[\d,]*(?:\.\d+)?)(?!\.?\d|\s*(?:%|per|games?\b))")
SAID = re.compile(r"^(?:'s|,|\s*\(|\s+(?:also |alone |then |and |himself )*(?:scored|had|put up|dropped|posted|went for|"
                  r"finished (?:with|at)|added|delivered|contributed|poured in|closed (?:with|at)|totall?ed|"
                  r"(?:gave|scored) (?:him|them)|led (?:him|them|everyone) with))\s*$")
STREAKS = (re.compile(r"\b(won|lost|winning|losing|dropped)\s+" + NUM + r"\s+(?:straight|in a row|consecutive)"),
           re.compile(NUM + r"[- ](?:straight|consecutive|game|week)\s+(win|loss|winning|losing)"),
           re.compile(ORD + r"\s+(?:straight|consecutive)\s+(win|loss)"),
           re.compile(r"\b(win|loss)\b[^.;,]{0,20}?\b" + ORD + r"\s+in a row"))
STREAK_THEN = re.compile(r"\b(?:longest|first|season-|in (?:the|this|that) (?:matchup|series)|head-to-head|over|against|of the season)\b")
STREAK_OVER = re.compile(r"\b(?:snapp\w+|end(?:ed|s|ing)|broke|stopp\w+|(?:was|is) over)\b")
WL = re.compile(r"(?<![\d.-])(\d{1,2})-(\d{1,2})(?![\d-]|\.\d|%)")
PLACE = re.compile(r"\b(?:(alone|tied)\s+(?:in|for|at)\s+(?:the\s+)?|in\s+)(top|first|second|third|fourth|last|1st|2nd|3rd|"
                   r"4th)(?:\s+(place))?\b(?!\s*(?:half|quarter|round|games?|weeks?|wins?|on|to|time|start|of|pick|\d))")
PLACE_IN = re.compile(r"\b(?:odds|cup|points|scoring|race|award|grade|rankings?|draft|bracket|history|roster|keep)\b")
OF_FOUR = re.compile(r"(?<!second-)(?<!second )(?<!third-)(?<!third )\b(best|highest|most|biggest|largest|top|worst|lowest|fewest|least|smallest)\b"
                     r"(?:[ -][a-z-]+){0,4}?\s+(?:of the four|in the league|of all four|of any (?:manager|team))")
LOW = {"lowest", "fewest", "least", "smallest"}
LOWER_IS_BETTER = re.compile(r"missed|bench|blunder|injur|out_|lost|against|allowed|il_games|games_out|wasted|_out")
VS_PROJ = re.compile(r"(\d+(?:\.\d+)?)%\s+(above|over|better than|below|under|short of|worse than)\s+"
                     r"(?:his |its |their |the |yahoo's )?projections?\b(?!\s+(?:over|since))")
TRADED = re.compile(r"^\s+(?:also |just |then )?(?:traded|sent|dealt|shipped|swapped)\b")
RETURNS = re.compile(r"\b(?:returns?|returning|comes? back|is back|be back|back (?:on|by|in|for|from)|expected back|"
                     r"out (?:for|until|through)|weeks? away|day-to-day|re-evaluat\w+)\b")
TITLES = re.compile(r"\b(?:reigning|defending|champions?|championships?|won (?:the|a|his) "
                    r"(?:\w+ )?(?:title|league|bracket|cup|playoffs?))\b")


@dataclass
class Facts:
    week: int = 0
    score: dict = field(default_factory=dict)
    opp: dict = field(default_factory=dict)
    won: dict = field(default_factory=dict)          # True | False | None (a tie)
    record: dict = field(default_factory=dict)       # (W, L, T)
    order: list = field(default_factory=list)
    streak: dict = field(default_factory=dict)       # ("win" | "loss", n)
    owners: dict = field(default_factory=dict)       # player -> {managers}, this report and the last
    fields: dict = field(default_factory=dict)       # field -> {manager: value}, all four managers
    vs_proj: dict = field(default_factory=dict)


# the parts of a report that put a player under the manager who has, or had, him this season
# (never the record book: another season's)
OWNED_IN = ("rosters", "matchup_summaries", "team_stats", "report_cards", "waiver_roi", "what_if", "bench_report",
            "current_team_health", "season_health", "consistency_scores", "player_of_week", "best_worst")


def _norm(x) -> str:
    return cc.norm(str(x)).strip()


def _owners(report: dict, vocab, out: dict) -> None:
    """Every player a report puts under one manager (his roster, his starters,
    his adds, his performers), however it nests it."""
    def walk(o, who, key=""):
        if isinstance(o, dict):
            m = _norm(o.get("manager")) if isinstance(o.get("manager"), str) else None
            who = m if m in vocab.managers else who
            for k, v in o.items():
                nk = _norm(k)
                w = who
                if nk in vocab.managers:
                    w = nk
                elif k.endswith(("_a", "_b")) and isinstance(o.get("manager_" + k[-1]), str):
                    w = _norm(o["manager_" + k[-1]])
                walk(v, w, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, who, key)
        elif isinstance(o, str) and who and " " in o:
            c = vocab.canon.get(_norm(o))
            if c and not vocab.is_manager(c):
                out.setdefault(c, set()).add(who)
    walk({k: report.get(k) for k in OWNED_IN}, None)
    for k in ((report.get("metadata") or {}).get("season_performers") or {}).get("joined") or {}:
        m = re.match(r"(.+) \((\w+)\)$", k)
        if m:
            walk({_norm(m.group(2)): [m.group(1)]}, None)


def _fields(o, managers: set, out: dict, path="") -> None:
    """{"path.key": {manager: number}} wherever a list or a dict holds all four."""
    rows = None
    if isinstance(o, list) and o and all(isinstance(x, dict) and isinstance(x.get("manager"), str) for x in o):
        rows = {_norm(x["manager"]): x for x in o}
    elif isinstance(o, dict) and {_norm(k) for k in o} == managers:
        rows = {_norm(k): v for k, v in o.items()}
    if rows is not None and set(rows) == managers and all(isinstance(v, dict) for v in rows.values()):
        for k in set.intersection(*(set(v) for v in rows.values())):
            vals = {m: v[k] for m, v in rows.items()}
            if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals.values()):
                out[f"{path}.{k}"] = {m: float(v) for m, v in vals.items()}
    items = o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ()
    for k, v in items:
        if isinstance(v, (dict, list)):
            _fields(v, managers, out, f"{path}.{k}")


def facts(report: dict, vocab, previous: Optional[dict] = None) -> Facts:
    f = Facts(week=int((report.get("metadata") or {}).get("week") or 0))
    for mu in report.get("matchup_summaries") or []:
        a, b = _norm(mu["manager_a"]), _norm(mu["manager_b"])
        f.score.update({a: float(mu["score_a"]), b: float(mu["score_b"])})
        f.opp.update({a: b, b: a})
        d = f.score[a] - f.score[b]
        f.won.update({a: None if d == 0 else d > 0, b: None if d == 0 else d < 0})
    for r in report.get("current_standings") or []:
        p = [float(x) for x in str(r["record"]).split("-")]
        f.record[_norm(r["manager"])] = tuple(p + [0.0] * (3 - len(p)))
        f.order.append(_norm(r["manager"]))
    for m, s in (report.get("current_streaks") or {}).items():
        w, l = int(s.get("win_streak") or 0), int(s.get("loss_streak") or 0)
        k = _norm(m)
        if k in f.won and f.won[k] == (w > 0) and (w > 0) != (l > 0):    # and it agrees with this week's result
            f.streak[k] = ("win", w) if w else ("loss", l)
    for rep in (report, previous or {}):
        _owners(rep, vocab, f.owners)
    _fields(report, set(vocab.managers), f.fields)
    for c in report.get("report_cards") or []:
        if c.get("vs_projection") is not None:
            f.vs_proj[_norm(c["manager"])] = float(c["vs_projection"])
    return f


def _printed(v: float) -> set:
    """v as a draft may print it: one decimal (either rounding of a half), two, or as an integer it is."""
    out = {f"{v:.1f}", f"{v:.2f}", f"{int(abs(v) * 10 + 0.5) / 10:.1f}"}
    return out | {f"{v:.0f}"} if abs(v - round(v)) < 1e-9 else out


def _is(raw: str, v: float) -> bool:
    return raw.replace(",", "").lstrip("+-") in _printed(abs(v))


def margin(f: Facts, m: str) -> tuple:
    """(his score - his opponent's, the same from the two printed scores)."""
    a, b = f.score[m], f.score[f.opp[m]]
    return a - b, round(a + 1e-9, 1) - round(b + 1e-9, 1)


def _places(f: Facts, m: str) -> tuple:
    """(first place, last place, his place in the standings): the first two differ when he's level."""
    def pct(x):
        w, l, t = f.record[x]
        return (w + 0.5 * t) / (w + l + t) if w + l + t else 0.0
    v = pct(m)
    return (1 + sum(pct(x) > v + 1e-9 for x in f.record), sum(pct(x) >= v - 1e-9 for x in f.record),
            f.order.index(m) + 1)


def _count(w: str) -> int:
    return int(re.match(r"\d+", w).group(0)) if w[0].isdigit() else WORDS.get(w) or ORDS[w]


class _Unit:
    """One sentence: what it says wrong, whether anything it says was settled, and what wasn't."""

    def __init__(self, u, f: Facts, vocab, pool):
        self.u, self.f, self.vocab, self.pool = u, f, vocab, pool
        self.t = cc.norm(u.text)
        self.spans = vocab.spans(u.text)
        self.men = [s for s in self.spans if s[2] in f.score]
        self.players = [s for s in self.spans if not vocab.is_manager(s[2])]
        self.other_time = bool(ANOTHER_TIME.search(re.sub(rf"\bweeks? {f.week}\b", "", self.t)))
        self.wrong, self.open, self.ok = [], False, False
        head = [m for m in u.head_ents if m in f.score]
        self.head = head[0] if len(head) == 1 else None       # a report card's manager

    def say(self, m: str) -> str:
        return " ".join(w[:1].upper() + w[1:] for w in m.split())

    def settle(self, right: bool, why: str) -> None:
        if right:
            self.ok = True
        else:
            self.wrong.append(why)

    def who(self, at: int) -> Optional[str]:
        """The manager a claim at `at` is about: the last one named before it who isn't the object of
        a verb ("beating Benton"), with no "he" in between (whose?); nobody named: the block's own."""
        before = [(a, b, c) for a, b, c in self.men if a < at]
        if before:
            subj = [x for x in before if not OBJECT.search(self.t[:x[0]])]
            if subj and (subj[-1][2] == self.head or not PRONOUN.search(self.t[subj[-1][1]:at])):
                return subj[-1][2]
            return None if subj else self.head
        return self.head

    # -- the checks
    def result(self) -> None:
        f = self.f
        for x in CARD_LINE.finditer(self.t):                  # "Lost to Garrett by 211.0", under his own name
            n = next((c for a, _b, c in self.men if a == x.end()), None)
            if self.head and n and n != self.head:
                w, l = (n, self.head) if x.group(1).startswith("lost") else (self.head, n)
                self.settle(f.opp[w] == l and f.won[w] is True, f"{self.say(l)} did not lose to {self.say(w)}")
        for i, (a, b, m) in enumerate(self.men):
            for c, _d, n in self.men[i + 1:i + 2]:
                gap = self.t[b:c]
                if m == n or len(gap) > 70:
                    continue
                if self.t[b - 2:b] == "'s":
                    gap = "'s" + gap
                w, l = (m, n) if BEAT.match(gap) or WON_OVER.match(gap) else (n, m) if LOST_TO.match(gap) else (None, None)
                if w is None:
                    continue
                if self.other_time or (f.opp[w] != l and self.u.section != 1):
                    self.open = True
                elif f.opp[w] != l:
                    self.settle(False, f"{self.say(w)} and {self.say(l)} didn't play each other in week {f.week}")
                else:
                    self.settle(f.won[w] is True, f"{self.say(l)} beat {self.say(w)}" if f.won[l]
                                else f"{self.say(w)} and {self.say(l)} tied")
        for x in BY.finditer(self.t):
            m = self.who(x.start())
            if self.other_time or m is None:
                self.open = True
                continue
            lost = x.group(1) in ("lost", "loses", "loss", "fell")
            real, shown = margin(f, m)
            if f.won[m] is not None and lost == f.won[m]:
                self.settle(False, f"{self.say(m)} {'won' if f.won[m] else 'lost'}")
            self.settle(_is(x.group(3), real) or _is(x.group(3), shown),
                        f"the margin was {abs(shown):.1f}, not {x.group(3)}")

    def scores(self) -> None:
        if self.other_time:
            return
        for a, b, m in self.men:
            if OBJECT.search(self.t[:a]):
                continue                                      # "edged Hayden 1,810.5 to 1,785.0": the winner's
            x = re.match(r"(?:'s)?\s*\(?(?:\s*(?:won|scored|had|put up|finished (?:with|at)|posted)\s+)?"
                         r"(\d,?\d{3}\.\d+)\b", self.t[b:])
            if not x:
                continue
            own = _is(x.group(1), self.f.score[m])
            other = [o for o, v in self.f.score.items() if o != m and _is(x.group(1), v)]
            if own or other:
                self.settle(own, f"{x.group(1)} is {self.say(other[0]) if other else ''}'s score; "
                                 f"{self.say(m)} scored {self.f.score[m]:,.1f}")

    def player_points(self, nums: list) -> None:
        for n in nums:
            if n.kind != "num" or cc._sig_digits(n) < 3 or not n.decimals or \
                    re.match(r"\s*(?:projected |season |actual )*(?:fppg|a (?:game|start)|per )", self.t[n.pos + len(n.raw):]):
                continue                                      # points, not a rate
            near = [(a, b, c) for a, b, c in self.players if b <= n.pos and n.pos - b <= 45]
            if not near:
                continue
            a, b, p = max(near)
            gap = ("'s" if self.t[b - 2:b] == "'s" else "") + self.t[b:n.pos]
            if not SAID.match(gap):
                continue
            recs = [self.pool.records[r] for r in cc._matches(n, self.pool) if r >= 0 and
                    p in self.pool.records[r].ents]
            if not recs:
                self.settle(False, f"no source gives {self.say(p)} {n.raw}")
                continue
            self.ok = True
            day = re.match(r"[^.;,\d]{0,40}?\bon ((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2})\b",
                           self.t[n.pos + len(n.raw):])
            if not day:
                continue
            said = next(((cc.MONTHS[d.group(1)[:3]], int(d.group(2))) for d in cc._DATE.finditer(day.group(1))), None)
            have = set()
            for r in recs:
                have |= {(int(x.group(1)), int(x.group(2))) for x in re.finditer(r"\b20\d\d-(\d\d)-(\d\d)\b", r.text)}
                have |= {(cc.MONTHS[x.group(1)[:3]], int(x.group(2))) for x in cc._DATE.finditer(r.text)}
            if have:
                self.settle(said in have, f"{self.say(p)}'s {n.raw} wasn't on {day.group(1).capitalize()}")
            else:
                self.open = True

    def owner(self) -> None:
        for a, b, m in self.men:
            if self.t[b - 2:b] != "'s":
                continue
            p = next((c for x, _y, c in self.players if x == b + 1), None)
            if p is None or p not in self.f.owners:
                continue
            if m in self.f.owners[p]:
                self.ok = True
            elif THEN.search(self.t):
                self.open = True
            else:
                self.settle(False, f"{self.say(p)} is {' or '.join(sorted(self.say(x) for x in self.f.owners[p]))}'s")

    def records(self) -> None:
        for x in WL.finditer(self.t):                         # its own pattern: "moved to 3-5." ends a sentence
            w, l, at = int(x.group(1)), int(x.group(2)), x.start()
            m = self.who(at)
            if m is None or m not in self.f.record or w + l != sum(self.f.record[m][:2]) or self.f.record[m][2]:
                continue                                      # a season series, an all-time record: not his W-L
            around = self.t[max(0, at - 40):at + 40]
            if re.search(r"series|all-play|expect|luck|\bif\b|would|projected|against|since|when|on the road", around):
                continue
            named = {c for _a, _b, c in self.men} | {m}
            self.settle(any(self.f.record.get(x, ())[:2] == (w, l) for x in named),
                        f"{self.say(m)} is {self.f.record[m][0]:.0f}-{self.f.record[m][1]:.0f}, not {w}-{l}")

    def place(self) -> None:
        for x in PLACE.finditer(self.t):
            how, spot = x.group(1), x.group(2)
            if not how and not x.group(3) and spot not in ("first", "last"):
                continue
            m = self.who(x.start())
            clause = re.split(r"[;:]", self.t[max(0, x.start() - 60):x.end() + 40])
            if PLACE_IN.search(" ".join(clause)):
                continue
            if m not in self.f.record or self.other_time:
                self.open = True
                continue
            k = 1 if spot == "top" else _count(spot)
            lo, hi, at = _places(self.f, m)
            right = (lo == hi == k) if how == "alone" else (lo < hi and lo == k) if how == "tied" else (lo <= k <= hi)
            mark = f"tied for {lo}" if lo < hi else str(lo)
            self.settle(right, f"{self.say(m)}'s place is {mark} ({self.f.record[m][0]:.0f}-{self.f.record[m][1]:.0f})")

    def streaks(self) -> None:
        for i, rx in enumerate(STREAKS):
            for x in rx.finditer(self.t):
                g = x.groups()
                kind, cnt = (g[0], g[1]) if i in (0, 3) else (g[1], g[0])
                kind = "win" if kind.startswith(("w",)) else "loss"
                m = self.who(x.start())
                a = max(self.t.rfind(c, 0, x.start()) for c in ",;:(") + 1
                b = min([k for k in (self.t.find(c, x.end()) for c in ",;:)") if k >= 0] or [len(self.t)])
                part = self.t[a:b]
                if (m is None or m not in self.f.streak or STREAK_THEN.search(part) or ANOTHER_TIME.search(part)
                        or STREAK_OVER.search(self.t)):
                    self.open = True
                    continue
                have = self.f.streak[m]
                self.settle(have == (kind, _count(cnt)),
                            f"{self.say(m)} has {'won' if have[0] == 'win' else 'lost'} {have[1]} straight")

    def of_four(self, nums: list) -> None:
        for x in OF_FOUR.finditer(self.t):
            word = x.group(1)
            before = [n for n in nums if n.pos < x.start() and x.start() - n.pos < 60 and n.kind in ("num", "pct")]
            m = self.who(x.start())
            if not before or m is None or self.other_time:
                self.open = True
                continue
            n = before[-1]
            hit = {k: v for k, v in self.f.fields.items() if _is(cc._raw_digits(n), v[m])}
            if not hit:
                self.open = True
                continue

            def stands(k, v):
                low = word in LOW or (word in ("best", "worst") and bool(LOWER_IS_BETTER.search(k)) == (word == "best"))
                return abs(v[m] - (min if low else max)(v.values())) < 0.051
            right = any(stands(k, v) for k, v in hit.items())
            k, v = next(iter(hit.items()))
            self.settle(right, f"{n.raw} is not the {word} of the four ({k.rsplit('.', 1)[-1]}: "
                               + ", ".join(f"{self.say(a)} {b:,.1f}" for a, b in sorted(v.items(), key=lambda i: -i[1])) + ")")

    def projection(self) -> None:
        for x in VS_PROJ.finditer(self.t):
            near = [s for s in self.spans if s[0] < x.start()]
            m = near[-1][2] if near else self.who(x.start())
            if m not in self.f.vs_proj or not _is(x.group(1), self.f.vs_proj[m]):
                continue
            up = x.group(2) in ("above", "over", "better than")
            v = self.f.vs_proj[m]
            self.settle(v == 0 or up == (v > 0), f"{self.say(m)}'s starters were {abs(v):.1f}% "
                                                 f"{'above' if v > 0 else 'below'} projection")

    def trade(self) -> None:
        for i, (a, b, m) in enumerate(self.men[:-1]):
            if not TRADED.match(self.t[b:]):
                continue
            n = next((c for x, _y, c in self.men[i + 1:] if c != m and self.t[:x].rstrip().endswith((" to", " with"))), None)
            ps = {c for x, _y, c in self.players if x > b}
            if n is None or not ps:
                continue
            deals = [r.ents for r in self.pool.records if "trade" in r.text and {m, n} <= r.ents]
            missing = sorted(p for p in ps if not any(p in e for e in deals))
            self.settle(not missing, f"no source has a trade of {self.say(missing[0]) if missing else ''} between "
                                     f"{self.say(m)} and {self.say(n)}")

    def run(self) -> "_Unit":
        nums = cc.extract_numbers(self.u.text)
        self.result()
        self.scores()
        self.player_points(nums)
        self.owner()
        self.records()
        self.place()
        self.streaks()
        self.of_four(nums)
        self.projection()
        self.trade()
        if (self.players and RETURNS.search(self.t)) or TITLES.search(self.t):
            self.open = True
        return self


def check(draft: str, pool, vocab, report: dict, previous: Optional[dict] = None,
          exempt_sections=cc.EXEMPT_SECTIONS) -> tuple:
    """(findings, unchecked): see the module's head. unchecked: Findings of kind "unchecked", never counted as one."""
    if not report.get("matchup_summaries"):
        return [], []
    f = facts(report, vocab, previous)
    found, unchecked = [], []
    for u in cc.split_units(draft, vocab):
        if u.section in exempt_sections or u.is_row:
            continue
        r = _Unit(u, f, vocab, pool).run()
        for why in dict.fromkeys(r.wrong):
            found.append(cc.Finding(KIND, u.section, u.line, why, u.text[:200]))
        if r.open and not r.wrong and not cc.LORE_TAG.search(u.raw):
            unchecked.append(cc.Finding("unchecked", u.section, u.line, "", u.text[:300]))
    return found, unchecked
