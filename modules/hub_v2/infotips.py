"""
hub_v2/infotips.py -- every InfoTip (the small i beside a non-obvious number),
written once and reused wherever the concept appears. For Nick to approve in
review (4b); change the words here and nowhere else.

Each: (title, one or two plain sentences). They say what the number means and
how to read it, not how it is computed.
"""

TIPS = {
    "title_odds": ("Title odds",
                   "The chance this team finishes first in the regular season (weeks 1\u201315), from the "
                   "engine's simulation of every game left. The change is since the run before. Power rankings go by "
                   "title odds; Standings by winning percentage (a T counts half), then head-to-head, then points. "
                   "A T ends a streak. Markers: a "
                   "week's results, a closing line, a trade. On the chart, Playoffs is the chance of winning the "
                   "bracket (weeks 16\u201321) and Cup the chance of winning the Cup (weeks 22\u201323)."),                    # HC1 L1, L3
    "win": ("Win %",
            "The chance this team wins this week's matchup, from the engine's simulation of the games left. "
            "It moves with each day's results, injury tags and lineup changes."),
    "keep": ("Keep %",
             "The chance he is one of this team's keepers next season (the team's keeper line, 5 or 6), "
             "from the keeper model the newsletter's Keeper Watch uses. Rank: his place on the team by keep "
             "chance."),                                                             # HC1 T16
    # R4 (12-16): Team > Keepers as bars; the old table's three column definitions are here
    "keep_all": ("Keep %",
                 "The chance he is one of this team's keepers next season (the team's keeper line, 5 or 6), from the "
                 "keeper model the newsletter's Keeper Watch uses. Everyone on this team, in IL slots too, ranked by "
                 "keep chance; the ones above the line are the likely keepers."),
    "proj": ("Proj",
             "Yahoo's projected fantasy points per game for him for the rest of the season."),
    # MC1 (12-02): the matchup card's pill; the words are the handoff's (s.2)
    "mc_vs_proj": ("vs proj",
                   "Points from the games your starters played this week, minus their projections for those "
                   "games at the start of the week. Games missed to injury or rest don't count against you."),
    "lines": ("The lines",
              "Spread: the favorite's projected margin. Total: both teams' projected points added together. "
              "Moneyline: American odds; \u2212200 means risking 200 to win 100, +200 winning 200 on 100."),
    # 4c1: the ratings. OVR's words are 4a decision 1's; FG% & TOs' are 4a2
    # decision 5's; the rest are for Nick's approval.
    "ovr": ("OVR",
            "How good he is per game when he plays: his fantasy production judged on his whole NBA record "
            "(rostered or not), this season, and his age, on a fixed 40-99 scale that means the same every year. "
            "It isn't about games left or how often he plays: that's DUR."),
    "prov": ("Prov.",
             "Small sample: this rating will settle as he plays more."),
    "pot": ("POT",
            "His keeper value: next season's projected fantasy points per game, from his whole NBA record "
            "(rostered or not) and this season, moved a year along the NBA's age curve, on the fixed 40-99 "
            "scale. Keep chance is shown beside it, not inside it."),
    "dur": ("DUR",
            "Durability: how often he plays when his team does, over his last three NBA seasons and this one, "
            "on its own 40-99 scale. A current injury is not in it: the injury tag says that."),
    "fppg": ("FPPG",
             "Fantasy points per game in his NBA games this season, on a league roster or not. Where his "
             "league-roster figure differs, it is the line under the tiles."),
    "grades": ("Grades",
               "Each grade ranks him among the players on league rosters, this season only: A+ is the top 5%, "
               "D the bottom 5%. Tap a grade for what it measures."),
    # 4a4 s.4: the nine tiles (this season only; the archetype and OVR carry the history)
    "grade_scoring": ("Scoring", "Fantasy points per game from his points, this season."),
    "grade_shooting": ("Shooting", "Fantasy points per game from his made threes, this season."),
    "grade_playmaking": ("Playmaking", "Fantasy points per game from his assists, this season."),
    "grade_rebounding": ("Rebounding", "Fantasy points per game from his rebounds, this season."),
    "grade_steals": ("Steals", "Fantasy points per game from his steals, this season."),
    "grade_blocks": ("Blocks", "Fantasy points per game from his blocks, this season."),
    "grade_efficiency": ("Efficiency",
                         "Fantasy points per game from his makes, misses and turnovers, this season: high means "
                         "he shoots well and rarely turns it over."),
    "archetype": ("Archetype",
                  "What kind of player he is over his last three seasons and this one. The grades below are "
                  "this season only."),
    # HUB-B (4a5 s.8): the card's minutes chip (ratings.minutes_tags; its last_games is 5)
    "minutes_tag": ("Minutes trend",
                    "Minutes per game over his last 5 games against his earlier games this season."),
    "grade_durability": ("Durability",
                         "How often he plays when his team does, this season and his last three in the league. "
                         "It shows after 16 team games."),
    "grade_consistency": ("Consistency",
                          "How steady his games are: the smaller the swings around his average, the higher. "
                          "It shows after 16 games."),
    "grade_schedule": ("Schedule",
                       "His NBA team's games over the next 3 fantasy weeks, the games grid's weeks. The count "
                       "is beside the letter."),
    # 4a3: the minutes (the card's Season line; the roster's MIN columns carry their own notes)
    "min": ("MIN",
            "Minutes per game in his NBA games this season. MIN \u0394: his minutes per game over the last "
            "14 days against his season, a sign of a bigger or smaller role. It shows from 4 games in the "
            "last 14 days."),
    # 4c3: the Market tab's Advice view
    "advice": ("Advice",
               "The engine's plan for each team, up to its adds left. Each move is priced after the one before it, "
               "as the change in your chance to win each week; an IL activation is priced against leaving him in "
               "IL, which blocks every move. Advice, not a rule. Expected starts: the average over the "
               "simulated weeks, where players get hurt and Q tags play or sit at random, so it carries "
               "decimals; Team \u203a Schedule's startable games are the exact fill on the known schedule "
               "and today's tags. Both use the same daily lineup fill, so they differ only by the chances."),
    # 5e: Matchups > Next week (its definitions, out of the cards)
    "next_week": ("Next week",
                  "Startable games: games each team can actually start next week, the daily 10, with players in "
                  "IL slots and players who are out left out: the same numbers as Team \u203a Schedule. Light "
                  "day: 4 or fewer of the team's players have a game; overflow: more than 10, so someone sits. "
                  "Out or IL: how many players each team has in an IL slot or out; the Preview names them, "
                  "with a return date when there is one. The early "
                  "look is the title-odds simulation's for that week, with rosters as they will stand; the "
                  "line itself is set at Monday's close."),
    # R4 (rule A.6): the manager card's Every season strip, the legend that stood under it
    "mgr_strip": ("Every season",
                  "His finish in each regular season; tap one for that season. \u2605 League Championship, \u25c6 playoff "
                  "title, \u2013 no playoffs that season. Dashed: standings and brackets only. Outlined: this "
                  "season, so far."),
    # R4 (rule A.6): the captions that stood under Matchups' finished weeks
    "last_week": ("Last week", "How last week ended, and how Monday's closing line did. vs proj: points from the games "
                               "a team's starters played, minus their projections at the start of the week."),
    "past_week": ("Final scores", "How the week ended, and how its closing line did. vs proj, where it shows: points "
                                  "from the games a team's starters played, minus their projections at the start of "
                                  "the week."),
    # HC1 (12-01, Nick's approval of the inventory, row M1): the Games grid's standing note, moved
    "games_grid": ("Games grid",
                   "Starts: games that fit a starting lineup, for players who will play. Shaded within each week, "
                   "so a short week compares fairly. Later weeks count pending moves. Idle: games by players who "
                   "sit. \u2020 out tonight on the NBA's injury report. Darker = more starts than the other "
                   "teams that week. Tap a cell for its days."),                  # R1 (rule A.6): the grid's caption
    # HD1 (12-21): the matchup Summary's first card (for Nick to approve)
    "week_ahead": ("The week ahead",
                   "What each team has left this week. Starts left: games that fit one of the 10 starting spots. "
                   "Overflow: games left on the bench with no spot. Projected per start: projected points left, "
                   "divided by starts left. Two numbers, like 40\u201341: a questionable player decides it. "
                   "\"Was\": the number at Monday's close. Bold: the better side."),
    # R1 (12-14): the matchup Summary's lead chart; its legend lives here (rule A.6)
    "mu_nights": ("The week, night by night",
                  "Each night, both teams' fantasy points side by side, in their colours. A night already played "
                  "is solid, with the night's winner and his margin on top. A night to come is dashed: the "
                  "line's projection, with each team's starts left on top (first team \u00b7 second team). "
                  "Tap a night for its box score."),
    # HC1 T7 and T13: Team > Schedule's Startable games and Players by day
    "startable": ("Startable games",
                  "Games the team can actually start: the daily 10, without players in IL slots or out. Later "
                  "weeks count pending moves. The badge: your place among the four teams that week; the league "
                  "average is the four teams'. Empty slots: starting slots no one fills. Light day: 4 or fewer of "
                  "your players have a game; overflow day: more than 10, so someone sits. Total games: games your "
                  "players will play. Idle: games by players who sit. Pts if all play: your starters' projected "
                  "points with nobody missing a game; a matchup's Projected points left is lower, because it counts "
                  "each man's chance of missing one. A green or red tile: better or worse than the league that week (its arrow: above or "
                  "below the average). The bars: each day's starts, the number on top (amber on a light day); a "
                  "light block, a start if the Q plays; a red outline, an empty slot; grey over the line, \"+N\" "
                  "players with a game who sit. ~ an estimated day; \u2020 out tonight on the NBA's injury report. "
                  "Tap a day for who plays."),        # R2b (rule A.6): the legends of the tiles and the bars
    "players_by_day": ("Players by day",
                       "A filled dot: he starts. Half filled: he starts if the Q plays. A ring: idle, he has a "
                       "game and sits. OUT: out; REST: rests; IL: in an IL slot. G: his games; S: his starts. "
                       "A bar between two days: a back-to-back. A boxed cell or ~: a game the NBA hasn't "
                       "scheduled yet. REST: the commissioner's call, a back-to-back's second night. \u2020 out "
                       "tonight on the NBA's injury report. Light day: 4 or fewer players with a game; overflow "
                       "day: more than 10. Gold head: a light day; dark: an overflow day."),   # R2b: the symbols
    # HC1 K2: Market > Available's range notes, moved (12-01's Proj FPPG clause included)
    "best_available": ("Best available",
                       "Games he will play in each week of the range, or over the whole range for Rest of season "
                       "(a week under way counts from today). Proj FPPG: Yahoo's projected points per game; Proj "
                       "pts: Proj FPPG times those games. Each range lists its own best free agents. Healthy: no "
                       "status tag."),
    # HC1 L15, L16, L19, L31: League's History and Awards headings
    "alltime": ("All-time standings",
                "Titles = League Championships (first in the regular season); Playoff = playoff titles. "
                "2014-15 and 2016-17 are standings and brackets only; 2015-16 was not played."),
    "trophy_case": ("Trophy case",
                    "The awards (MVP, Best pickup, Rookie of the Year, Trade of the Year and Most improved) count "
                    "for the manager the player won them for; Lineup manager, Draft of the year and Waiver king "
                    "are his own. Bust and Unluckiest are kept apart, not honours."),
    "draft": ("Draft",
              "OVR then: his OVR on opening day. Later: at the trade deadline (past seasons) or today."),
    # R3 (12-16): League > History's grades (modules/grades; the numbers here are league_config grades', pinned
    # by tests/test_r3_history_grades.py)
    "grades_draft": ("How draft grades work",
                     "Each pick (2024-25 on): his points in his drafter's starts that regular season, against what a "
                     "pick at that slot usually gives (one smooth curve through every graded pick, not that slot's "
                     "own average). 500 points of credit if anyone kept him the next season. Keepers aren't graded. "
                     "A manager's letter: his average pick, against how much an average of that many picks varies. "
                     "A+ to F is against the league's own graded picks."),
    "grades_trades": ("How trade grades work",
                      "Past seasons, each side on its own, in points: what the players he got scored in his starts "
                      "for the rest of that regular season, minus what the players he gave up scored in the other "
                      "side's starts; 500 for each of them he kept the next season, and what his picks became (est.: a "
                      "pick's usual points, when its draft can't be graded), both minus the other side's; and 1 point "
                      "per dollar he won or lost that season. A+ to F is against every past trade side."),
    "potw": ("Player of the Week",
             "The week's best player by fantasy points in his starts, among rostered players (the newsletter's "
             "pick)."),
    # 5e: Home's two cards (every line defined here)
    "nightly": ("Last night \u00b7 Tonight",
                "Last night: the night's 5 best games in the NBA by fantasy points, free agents included. "
                "Bench: on a team's bench, so it didn't count. Then each matchup's win chance this week, "
                "from the run before last night's first game to the latest run, as its Win % chart draws it; "
                "on a week's first day, last week's two matchups from the run before their last day to their "
                "finals. Tonight: each team's starters with a game today, of the 10 lineup spots (\u201c4 + 1 "
                "Q\u201d: a fifth if his Q plays), the same count as the games grid. Light day: 4 or fewer of "
                "the team's players have a game; overflow day: more than 10, so someone sits. \u2020 out "
                "tonight on the NBA's injury report. The card is as of the run time beside its heading."),
    "window": ("Moves window",
               "Moves happen once a fantasy week, on its Monday, from 12:01 AM until five minutes before that "
               "night's last game starts (Pacific time); a 14-day week has one window. Adds left: each team's "
               "adds this fantasy week, of 3; a claim in the group chat uses the week it's posted in and the "
               "player joins the next Monday. A drop in the chat frees the player for the coming week at once. "
               "A team with a player in an IL slot who no longer has an O, OFS, Q or D tag can only drop a "
               "player until he leaves it."),
    # Part B (5F_NOTES item 7; Advice goals handoff): the Advice tiles' Starts
    "advice_starts": ("Starts",
                      "Starts here are counted like Team \u203a Schedule: today's injury tags, filled day by day. "
                      "Advice's win chances use a simulation that also includes injury chances, so its average "
                      "can differ."),
    # Advice goals (Part D): the picker
    "advice_goals": ("Play for",
                     "Every goal ranks the moves you can make now, with this week's adds; out of adds, none. "
                     "Balanced is the default: your chance to win the next two matchups, with a veto on any move "
                     "that costs title odds. Each other goal looks for the move that does most for that goal "
                     "alone, and shows what it costs against Balanced's advice. The grid starts at the first week "
                     "a move can change. A different move shows only when "
                     "it beats Balanced's on the goal by more than the noise. The near goals are re-priced after "
                     "every Monday move; the far ones each night at 12:01 AM. Rest of "
                     "season prices its top moves on more simulations, so one move's title odds can differ there by "
                     "a few tenths. \u2248 #1: as good as the top move, "
                     "within the noise."),                                      # HC1 s.7 (Nick 12-01)
    # AR4 (12-08): the "adds to use" selector on Balanced and the near weeks
    "advice_packages": ("Adds to use",
                        "How many adds each plan spends. Each option is a whole plan of real players, its moves "
                        "priced together, so two pickups who fill the same open day count once, and its grid shows "
                        "them all from the day they join. A line says so when a plan with fewer adds ranks "
                        "higher, and a plan says so when it leaves a spot open. Bringing a player back from IL, or keeping "
                        "him there another week, costs no add; both are compared when you can still choose. The "
                        "buttons stop at your adds left this week. An IL line says which IL change the plan needs. "
                        "A last add worth less than 1% (the bar a last add must clear) is flagged. Plans are built "
                        "from the best single moves for each player you could drop; your GM prices any other set."),
    # 5e: the "I'm..." team picker (5D2 decision 1)
    "me": ("I'm\u2026",
           "Pick your team and the hub shows what's yours: Value to you on Players and Market, and Market's "
           "\u201cPlays on my light days\u201d. It's a convenience, not a login: the hub has one shared "
           "passphrase, so anyone can pick any team. It's remembered in this browser only."),
    # PC1 (12-02): the player card's Schedule tab and Keeper cards (the age curve's tip went with its chart)
    "card_sched": ("How he'd fit",
                   "Every week left in the season with its days. Dark: a game; pale: no game. Over the next three weeks each game "
                   "day is counted the way Advice counts an add: your lineup that day, filled "
                   "from your players who will play, with him added and nobody dropped. Green: he'd add a start (an "
                   "open seat he can fill). Slate: he plays, but starts only if you bench someone. A game before he "
                   "could join your roster stays dark: a pickup or trade now joins at the next Monday window. "
                   "For your own player, green is a day he starts and slate a day he sits. "
                   "Outlined in red: he's expected to be out. "
                   "An orange line marks both nights of a back-to-back."),         # R4a: the grid's legend
    # the Stats and Career tabs (PC2, 12-09; NB2, 12-25)
    "card_why": ("Why he's up or down",
                 "The change is his last 14 days against his whole season, in fantasy points a game. The four parts "
                 "add up to it, at the league's scoring: minutes at his season's rate; shots and free throws taken for "
                 "the minutes he plays, at what one is usually worth for him; making more or fewer of them than usual; "
                 "and everything else. It takes 4 games in the 14 days."),
    "card_worth": ("What he's worth to each team",
                   "Value to you, for all four teams: what he adds to each team's best lineups over the range you "
                   "pick, next to the best free agent (a free agent himself: next to the player that team would miss least). "
                   "The same numbers as Players and My team."),
    "card_log": ("Game log",
                 "Every game of his team. This season's vs proj is his fantasy points minus his projection for that "
                 "game, as the nightly run read it that day; earlier games (lighter) against that week's projection. "
                 "A missed game says why when a Yahoo tag, an injury entry or a rest entry recorded it. Start: "
                 "\u2713 his manager started him, \u2013 he sat on a league bench. Past seasons have neither. "
                 "Three-point attempts aren't on file, so 3P% is a dash."),
    "card_pts": ("Fantasy points by game",
                 "Each bar is a game he played; a short red mark is a team game he missed. Tap a bar to see its game, "
                 "or slide across for a stretch: the log and the averages follow. Past seasons are scored at today's "
                 "league scoring, so they compare with this season. All seasons starts in 2014-15, the first on file."),
    "card_cal": ("Career calendar",
                 "One row a season since 2017-18, one square a team game, darker for more fantasy points: under 20, "
                 "20\u201335, 35+. Red: missed. An empty square: a game to come this season. The line under the games: "
                 "whose roster he was on, in his manager's color. Slide sideways across the squares to pick any stretch, "
                 "over several seasons too; tap a season for all of it, a manager for the games with him, or a square "
                 "for its game. A long absence shows the 15 games he played before it beside the 15 after. FP per min: "
                 "all his points over all his minutes. NBA rank: by FPPG, among players with 20 or more games. Past "
                 "seasons at today's league scoring."),
    "card_league": ("In this league",
                    "How he got to each roster and how he left it, oldest first. An added or dropped day is his first or "
                    "last day on that roster. A draft pick's grade is his FPPG that season against what its round "
                    "usually gives."),
    "keep_why": ("What goes into it",
                 "A model fitted on every keeper decision since 2021-22: 24 rosters and who each manager kept. It "
                 "starts from a typical rostered player in his place, then adds or takes away for each thing about "
                 "him, and ends at his keep chance. Near 100% there is little room left, so a star's age or games "
                 "played barely move him. His teammates matter too: a roster keeps only so many, so a crowded one lowers everyone. The scoring "
                 "level is the same estimate his OVR comes from; a short NBA career counts for less until he has "
                 "more games."),
    "keep_race": ("The keeper race",
                  "Every player on the roster, ranked by keep chance: the chance he's one of the team's keepers "
                  "next season. The dashed line is the team's keeper count."),
    "keep_like": ("Keepers like him",
                  "Players within a year of his age and 3 OVR (2 years and 5 OVR when fewer than two fit), "
                  "rostered or free, ranked by keep chance. Free agents have none."),
}



# PF1 (12-07): Team > Roster's positional-fit line (hub_v2/fit)
TIPS["pos_fit"] = ("Light at a position",
                   "Counted like Team \u203a Schedule's grid, over its three weeks: each day's best lineup from the "
                   "players sure to play (a Q's game isn't counted). A start is lost to positions when a player "
                   "with a game sits while a seat is empty, because no open seat fits him. The fix adds a made-up "
                   "player of that position who plays every day you do, and counts the starts he wins back on "
                   "those days.")

# HC1 P1 (12-01): the Players list's heading kept OVR's InfoTip; it now says who is listed first
TIPS["players"] = ("Players", "Every rostered player, and the free agents the hub names. " + TIPS["ovr"][1])


# =============================================================================
# TS1 (11-29): Team > Stats, one InfoTip per team stat (modules/team_stats.STATS;
# the brainstorm's s.2a definitions). TS2 draws them; tip("ts_<key>") reads one.
# =============================================================================

TEAM_STATS = {
    'points_for': ('Points for',
        'Your weekly scores added up, finished weeks only.'),
    'points_against': ('Points against',
        "Your opponents' scores added up, finished weeks only."),
    'avg_week': ('Average week',
        'Your average weekly score, finished weeks.'),
    'median_week': ('Median week',
        'Your middle weekly score, finished weeks.'),
    'best_week': ('Best week',
        'Your highest weekly score.'),
    'worst_week': ('Worst week',
        'Your lowest weekly score.'),
    'consistency': ('Consistency (week-to-week SD)',
        'How much your weekly score swings: the standard deviation of your weeks. Lower is steadier.'),
    'starter_points': ("Starters' points",
        'Everything your starters scored, every logged day.'),
    'points_per_start': ('Points per start',
        "Starters' points divided by starts."),
    'more_starts': ('From more starts (vs league)',
        'How much of your gap to the league average comes from having more (or fewer) starts.'),
    'better_starts': ('From better starts (vs league)',
        'How much of your gap to the league average comes from scoring more (or less) per start.'),
    'vs_projection': ('Vs projection',
        "Your starters' points against their projections: +3% means 3% above."),
    'top_heavy': ("Top 3 scorers' share",
        "The share of your starters' points from your top 3 scorers."),
    'starts': ('Starts',
        'Roster games your starters played.'),
    'starts_per_week': ('Starts per week',
        'Your starts in finished weeks, divided by those weeks. Week 7 (14 days) counts as one week.'),
    'start_rate': ('Start rate',
        "Starts divided by roster games: how many of your players' games you started."),
    'seats_filled': ('Seats filled',
        'Daily starting seats (10 a day) holding a player whose team played, on every day with NBA games.'),
    'blunders': ('Blunders',
        'Bench games you could have started: an open seat, reached directly or by a reshuffle.'),
    'blunder_points': ('Blunder points',
        'What your blunders scored on the bench: pure points left behind.'),
    'dead_starts': ('Dead starts',
        "Starters who didn't play (hurt, resting or otherwise out)."),
    'bench_games': ('Bench games',
        'Roster games played on the bench that scored.'),
    'overflow': ('Overflow',
        'Bench games no seat could take without benching a starter who played.'),
    'lost_to_positions': ('Starts lost to positions',
        "Overflow on days a starting seat stood empty: a player who played sat on the bench because "
        "none of the open seats fit his positions. The rest of the overflow had no seat at all (more "
        "than 10 played)."),                                                  # PF1
    'bench_points': ('Bench points',
        'Everything scored on the bench.'),
    'potential_gain': ('Potential gain',
        "Each day's best swap plus your blunder points: what the best lineup would have added."),
    'lineup_cost_losses': ('Lineup-cost losses',
        'Weeks lost by less than the potential gain: the best lineup would have flipped them.'),
    'starts_lost': ('Starts lost',
        "Missed games he'd have started: he'd have been in that day's best lineup had he played."),
    'points_lost': ('Points lost',
        "What those starts would have added: the day's best lineup with him back, minus without."),
    'missed_games': ('Missed games',
        "Roster games a player didn't play (hurt, resting or otherwise out), bench included."),
    'il_games': ('IL games',
        'Games by players in IL slots, played or not.'),
    'il_played': ('IL games played',
        "IL games the player did play: he was in the slot, so the points didn't count. Not in games out."),
    'games_out': ('Games out',
        "Missed games plus the IL games they didn't play: everything your players sat out."),
    'out_rate': ('Out rate',
        "Games out divided by all your players' games, IL slots included."),
    'il_slot_days': ('IL slot-days used',
        'Days a player sat in one of your IL slots.'),
    'il_slot_share': ('IL slot-days used, of those available',
        'IL slot-days used, of the IL slots you had.'),
    'pickups': ('Pickups',
        'Players who joined by a pickup (not the draft, a keeper or a trade).'),
    'points_per_pickup': ('Points per pickup',
        'What your pickups scored as starters, per pickup.'),
    'pickups_stuck': ('Pickups that stuck',
        'Pickups still on your roster at the end (today, this season).'),
    'players_used': ('Players used',
        'Different players who started and played.'),
    'players_rostered': ('Players rostered',
        'Different players on your roster at any point.'),
    'share_keepers': ('Points from keepers',
        "The share of your starters' points from your keepers."),
    'share_draft': ('Points from the draft',
        "The share of your starters' points from players you drafted."),
    'share_pickups': ('Points from pickups',
        "The share of your starters' points from pickups."),
    'share_trades': ('Points from trades',
        "The share of your starters' points from players you traded for."),
    'potw_wins': ('Player of the Week wins',
        'Player of the Week wins by your players.'),
    'record': ('Record',
        'Your record, finished weeks (a tied week is a T). Regular season only.'),
    'all_play': ('All-play record',
        "Your record if you'd played every team every week. Regular season only."),
    'median_record': ('Median record',
        "Your record against the week's median score. Regular season only."),
    'all_play_wins': ('All-play expected wins',
        'All-play wins as expected wins: a third of your all-play wins each week. Regular season only.'),
    'luck': ('Luck (wins)',
        "Actual wins minus all-play expected wins. The four teams' luck adds to zero. Regular season only."),
    'opp_vs_avg': ('Opponents vs their own average',
        'How your opponents scored against you compared with their own weekly average. Regular season only.'),
    'schedule_strength': ('Schedule strength faced',
        "The average weekly score of the opponents you've faced. Regular season only."),
    'close_record': ('Close weeks',
        'Your record in weeks decided by under the close-week margin. Regular season only.'),
    'ats_record': ('Against the spread',
        "Your record against Monday's closing spread."),
    'line_wins': ('Expected wins from the lines',
        'Your closing win chances added up: the wins the lines expected.'),
    'vs_closing': ('Points vs the closing projection',
        "Your points minus the closing line's projection, weeks with a closing line."),
    'time_ahead': ('Time ahead',
        "The share of the week's priced runs with your win chance over 50%."),
    'title_odds': ('Title odds',
        'Your chance of the League Championship (first in the regular season).'),
    # TS2: today's roster (the team page's own Players rows), this season only
    'avg_age': ('Average age',
        "The average age of today's roster, IL slots included. This season only."),
    'team_ovr': ('Team OVR (average)',
        "The average OVR of today's roster, IL slots included: how good they are per game when they play. "
        "This season only."),
}
TIPS.update({f"ts_{k}": v for k, v in TEAM_STATS.items()})

# BX1 (11-29): the matchup box score (hub_v2/page_box). The team rows of its
# comparison reuse TEAM_STATS' words (ts_<key>); these are the rest.
TIPS.update({
    "bx_cat": ("Categories",
               "The starters' totals in this view: what counted toward the score. Bench games are in the box "
               "below, not here."),
    "bx_fg_pct": ("FG%",
                  "The starters' field goals made divided by attempted, in this view."),
    "bx_won": ("Where it's being won",
               "The score difference split by category, in the league's own scoring: each side's starters' "
               "points from rebounds, threes and so on. Points, shooting is points scored plus field goals and "
               "free throws made and missed. The rows add up to the score difference; a stat correction "
               "(Yahoo changed a line after it counted) gets a row of its own."),
    "bx_abs": ("Absences",
               "Missed games are games a player didn't play (hurt, resting or otherwise out: the logs can't "
               "tell which). Starts lost are the missed games he'd have started; points lost is what those "
               "starts would have added, the day's best lineup with him back minus without. A reason shows "
               "only when Yahoo's tag or the NBA's injury report gave one that day."),
})

# BX2 (12-02): a future night on the Box score, the day preview (hub_v2/preview_parts)
TIPS.update({
    "bx_pv_fpts": ("Projected fantasy points",
                   "The projected starters' projected points per game, added up: the lineup Team \u203a Schedule "
                   "counts, each player's projection as on his team page. A range when a Q's game is in doubt: "
                   "low if he sits, high if he plays."),
    "bx_pv_starts": ("Projected starts",
                     "Players with a game who fit a lineup slot, of 10. A range when a Q's game is in doubt."),
    "bx_pv_pps": ("Points per start, projected",
                  "Projected fantasy points divided by projected starts."),
    "bx_pv_empty": ("Empty seats",
                    "Lineup slots that no one with a game can fill."),
    "bx_pv_over": ("Overflow",
                   "Players with a game who sit: more than 10 play, or no open slot fits their position."),
    "bx_swing": ("How this night changes the week",
                 "The week's win chance from the live line's own simulation, read three ways: over every "
                 "simulated outcome (Now), and over the outcomes where this team's night lands in its bottom "
                 "quarter (Bad night) or its top quarter (Good night). The swing night is the night left with "
                 "the biggest gap between the two. A later week shows this once its line is priced."),
})

# FO1 (12-01): Teams > Front office's title chart (hub_v2/front_office)
# V4 (12-08): the Advice scorecard (modules/advice_scorecard.py); for Nick's review
TIPS["advice_scorecard"] = ("Scorecard",
                            "Each week's Advice pick as it stood when the window opened (Monday) and when the chat "
                            "window opened. Followed: he made that add and drop. Points: the added player's real "
                            "points in games he'd have started on this roster, minus the dropped player's, over the "
                            "weeks Advice priced. Pred: what Advice predicted. Followed picks: finished ones, "
                            "or the points so far until one is. Every pick: finished only, followed or not.")
# V3 (12-11): Advice's Trade ideas card (modules/trade_ideas.py, hub_v2/ideas_card.py)
TIPS["trade_ideas"] = ("Trade ideas",
                       "Trades the engine found that help both teams on at least one line: a week's win %, title "
                       "odds, money or next season (keepers and picks), and where neither team gives far more "
                       "than it gets. Value: this season's points over the best free agent, plus next season's "
                       "keepers and picks, as a season's points. Each is priced like a GM trade, from the "
                       "Monday it would take effect. Ranked for this team, by his team status. Updated nightly; "
                       "an idea whose players moved is dropped. Everyone sees every team's ideas.")
# R2a (12-14): My team > Front office's cards (hub_v2/front_office, hub_v2/trade_center); the tones' legend
# moved into Next 3 weeks' tip (rule A.6), and the trade ideas' method into the Trade Center's
from .tones import LEGEND as _TONE_LEGEND
TIPS["fo_stand"] = ("Where you stand",
                    "League Champion: the chance this team finishes first in the regular season (weeks "
                    "1\u201315). Playoffs: the chance it wins the playoffs (Playoff Champion). Cup: the chance it "
                    "wins the Cup (Cup Champion). Each change is since this week began. Money: League \u203a Money's expected "
                    "net, both pots (the regular season and the playoffs), this season.")
TIPS["fo_moves"] = ("Suggested moves",
                    "The engine's advice for this team, as Market \u203a Advice prices it: the best move for "
                    "each goal, Balanced first. The chips: adds left this week, the next window, pending claims. "
                    "Nothing here is a move until it's made.")
TIPS["fo_trade"] = ("Trade Center",
                    "The block: each team's stance, the players it lists (untouchable or on the block) and what "
                    "it's looking for; a team changes its own by a text to the commissioner or through its GM. "
                    "Scouting: each other team's status, standing, title odds, the stats it ranks 1st in, where "
                    "it's short (starts lost over the next 3 weeks), the top-round picks it holds and its adds "
                    "left this week. Ideas: " + TIPS["trade_ideas"][1])
TIPS["fo_ranks"] = ("How you rank",
                    "Team \u203a Stats' rows this season: the number and its rank among the four teams. 1st is "
                    "green and 4th red when a higher (or lower) number is better; a stat with no better "
                    "direction ranks most to least.")
TIPS["fo_weeks"] = ("Next 3 weeks",
                    "Each week's startable games (a range: the low end counts only sure players), the days with "
                    "few starts (light), the days with more players than slots (overflow, +N) and the starting "
                    "slots no one fills. Colours: " + _TONE_LEGEND + ".")
TIPS["fo_keepers"] = ("Keepers outlook",
                      "Each player's chance to be one of this team's keepers next season (the keeper watch), "
                      "best first, with the cut at next season's keeper count.")
TIPS["my_team"] = ("Whose team is this?",
                   "My team opens on the team you pick here (the same choice as I\u2019m\u2026 at the top). It's "
                   "a convenience, not a login: it's remembered in this browser only, and every team can still "
                   "be opened from the monograms on a team page.")
# R4a (12-16, rule A.6): the Detailed groups' caption; the Advice grid's caption and its two legends
TIPS["players_group"] = ("Players", "Tap a column for its definition, why a cell is a dash, and to sort.")
TIPS["advice_title_odds"] = ("Title odds", "The change in your chance of the League Championship. Assumes your injured "
                             "players come back and are activated.")          # GG1 (Nick, 12-30)
TIPS["advice_grid"] = ("Your next 3 weeks",
                       "Your lineup if you make no moves; with a move open, if you make only that move. Starts each day. Tap a day for who plays. Shaded yellow: a light day (4 or fewer play). "
                       "+2 on grey: two more with a game, on the bench. A dark outline: a seat empty (positions). "
                       "With a move open, the outline says what it changes: green, a start gained; red, a start "
                       "lost; blue, the bench changed. Comparing two moves: A on the grid, B marked where it "
                       "differs.")
TIPS["fo_leverage"] = ("Where your title odds are decided",
                       "Each bar: how many percentage points a win that week moves your League Championship "
                       "odds. Under it: your chance to win that week, from the same run: a separate simulation from the "
                       "matchup's own, so this week's can differ by about half a point.")


def tip(key: str) -> tuple:
    if key not in TIPS:
        raise KeyError(f"no InfoTip {key!r}: add it to modules/hub_v2/infotips.TIPS")
    return TIPS[key]


# =============================================================================
# 5d1 s.5 (Nick, 11-20: "Some of these columns are not intuitive."): every
# table column's definition. A tap on a column's header opens a small popover
# with its name, the definition below and, where the table sorts, a Sort
# button. {table: {column key: (name, one or two plain sentences)}}. For
# Nick's review (claude/5D1_RESULT); change the words here and nowhere else.
# A header with no entry here fails tests/test_5d1_page.py: a new column
# can't ship without one (5d2's Players groups and Market's sorts included).
# =============================================================================

COLUMNS = {
    "lines": {                                                              # CV1: "How the lines have done"
        "when": ("Weeks", "The weeks counted, and how many matchups they had."),
        "fav": ("Fav won", "How often the closing line's favorite won the week."),
        "cover": ("Fav covered", "How often the favorite also beat the spread."),
        "over": ("Overs", "How often the two teams scored more than the closing line's total."),
    },
    "roster": {
        "name": ("Player", "The player, his NBA team and positions, and any injury tag. Tap his name for his card."),
        "fppg": ("FPPG", "Fantasy points per game in his NBA games this season, on a league roster or not."),
        "gp": ("GP", "NBA games he has played this season."),
        "proj": ("Proj", "Yahoo's projected fantasy points per game for him for the rest of the season."),
        "next": ("Next", "Games he will play next fantasy week: his NBA team's games, less any he is expected "
                         "to miss."),
        "ovr": ("OVR", "How good he is per game when he plays, on a fixed 40-99 scale, with its change this "
                       "week. \"Prov.\" means it rests on few games and will settle."),
        "pot": ("POT", "His keeper value: next season's projected fantasy points per game, on the same 40-99 "
                       "scale."),
        "tv": ("Team value", "The points he adds to this team's best daily lineups over the next two weeks, "
                             "each roster as it stands, against the best free agent in his place. A few points "
                             "either way is within the noise."),                          # HC1 T4
        "tdelta": ("Title \u0394", "His Team value turned into title odds: how many points of title odds he is "
                                   "worth to this team right now. It prices a point at this week's stakes: the "
                                   "regular-season title through Week 15, the playoff title after."),   # HC1 T5
        "start": ("Start %", "Of his games while on this team this season, the share he was in a starting slot."),
        "l14": ("L14", "Fantasy points per game over the last 14 days."),
        "vsproj": ("vs Proj", "His FPPG this season minus Yahoo's projection for him: above zero, he is beating "
                              "it."),
        "trend": ("Trend", "His last 10 games as a small line, on one scale for the whole team."),
        "floor": ("Floor", "A bad game for him: 1 game in 10 is lower than this. Shows from 10 games."),
        "ceil": ("Ceil", "A big game for him: 1 game in 10 is higher than this. Shows from 10 games."),
        "boom": ("Boom %", "The share of his games at 1.25 times his FPPG or more. Shows from 10 games."),   # HC1 T6
        "bust": ("Bust %", "The share of his games at 0.75 times his FPPG or less. Shows from 10 games."),
        "min": ("MIN", "Minutes per game in his NBA games this season."),
        "mind": ("MIN \u0394", "His minutes per game over the last 14 days minus his season's: a bigger or "
                               "smaller role lately."),
        "nstarts": ("Next starts", "Of his games next week, how many fit this team's daily lineup of 10, the "
                                   "same daily fill the engine uses."),
        "gl": ("GL", "Games left this fantasy week that he will play."),
        "b2b": ("B2B", "Back-to-backs (games on two days in a row) in the next 3 fantasy weeks."),
        "avail": ("Avail %", "How often he plays when his NBA team does, this season with his history."),
        "missed": ("Missed", "His NBA team's games this season, while he was on it, that he did not play."),
        "back": ("Back", "When he is expected back, if he is out."),
        "keep": ("Keep %", "The chance he is one of this team's keepers next season, from the keeper model."),
        "keeprank": ("Keep rank", "His place on this team by keep chance, against the keeper line (the number "
                                  "the team keeps)."),
        "age": ("Age", "His age today."),
        "acq": ("Acquired", "How and when he joined this team: kept, drafted, a free-agent add or a trade."),
        "since": ("Since acq.", "Fantasy points per game since he joined this team."),
        "arch": ("Archetype", "What kind of fantasy player he is, from his last three NBA seasons and this one."),
        "share": ("Share", "His share of this team's fantasy points this season."),
        "best": ("Best", "His best game this season, in fantasy points."),
        "worst": ("Worst", "His worst game this season, in fantasy points."),
    },
    "players": {
        "name": ("Player", "The player, his manager (or FA for a free agent), positions and NBA team. Tap "
                           "his name for his card."),
        "ovr": ("OVR", "How good he is per game when he plays, on a fixed 40-99 scale that means the same every "
                       "year. \"Prov.\" means it rests on few games and will settle."),
        "pot": ("POT", "His keeper value: next season's projected fantasy points per game, on the same 40-99 "
                       "scale."),
        "dur": ("DUR", "Durability: how often he plays when his team does, over his last three NBA seasons and "
                       "this one, on its own 40-99 scale. A current injury isn't in it."),
        "fppg": ("FPPG", "Fantasy points per game in his NBA games this season, on a league roster or not."),
        "next": ("Next", "Games he will play next fantasy week: his NBA team's games, less any he is expected "
                         "to miss."),
        # 5d2 s.3: the Detailed groups
        "rank": ("Rank", "His place by FPPG among every player in this table."),
        "posrank": ("Pos rank", "His place by FPPG among the players in this table whose first listed position is "
                                "his: C4 is the fourth-best center here."),
        "keep": ("Keep %", "The chance he is one of his team's keepers next season, from the keeper model. A free "
                           "agent has no keep chance."),
        # 5e: the "I'm..." picker's columns (shown once a team is picked)
        "vtv": ("Value to you", "For a free agent on Market's lists: the points he would add to YOUR team's best "
                                "daily lineups over the next two weeks, swapped for the player whose loss costs "
                                "you least (no drop with an open spot). Priced each night for all four teams; "
                                "the column shows the team you picked with \u201cI'm\u2026\u201d."),
        "vtd": ("Title \u0394 to you", "Value to you as a change in your title odds (points of title odds), at "
                                       "your price of a point: the same price as the roster's Title \u0394."),
        "gp": ("GP", "NBA games he has played this season."),
        "total": ("Total FP", "His fantasy points in his NBA games this season."),
        "proj": ("Proj", "Yahoo's projected fantasy points per game for him for the rest of the season."),
        "vsproj": ("vs Proj", "His FPPG this season minus Yahoo's projection: above zero, he is beating it."),
        "par": ("PAR so far", "Points above replacement in his started games on league rosters this season: the "
                              "number the MVP race uses. Not odds."),
        "started": ("Started", "His NBA games this season played from a starting slot on a league roster."),
        "startpct": ("Start %", "Of his games on his current team this season, the share he started (Team > "
                                "Roster's number)."),
        "potw": ("POTW", "Player of the Week wins this season."),
        "best": ("Best", "His best game this season, in fantasy points, and the opponent."),
        "l7": ("L7", "Fantasy points per game over the last 7 days."),
        "l14": ("L14", "Fantasy points per game over the last 14 days."),
        "l30": ("L30", "Fantasy points per game over the last 30 days."),
        "trend": ("Trend", "His last 10 games as a small line, on one scale for the whole table."),
        "floor": ("Floor", "A bad game for him: 1 game in 10 is lower than this. Shows from 10 games."),
        "ceil": ("Ceil", "A big game for him: 1 game in 10 is higher than this. Shows from 10 games."),
        "boom": ("Boom %", "The share of his games at 1.25 times his FPPG or more. Shows from 10 games."),
        "bust": ("Bust %", "The share of his games at 0.75 times his FPPG or less. Shows from 10 games."),
        "min": ("MIN", "Minutes per game in his NBA games this season."),
        "mind": ("MIN \u0394", "His minutes per game over the last 14 days minus his season's: a bigger or smaller "
                               "role lately."),
        "streak": ("Streak", "Hot: his FPPG over the last 4 weeks is more than 15% above Yahoo's projection; cold: "
                             "more than 15% below (the newsletter's line), from 4 games."),
        "b_min": ("MIN", "Minutes per game (Totals: his minutes this season)."),
        "b_pts": ("PTS", "Points per game (Totals: this season)."),
        "b_reb": ("REB", "Rebounds per game (Totals: this season)."),
        "b_ast": ("AST", "Assists per game (Totals: this season)."),
        "b_stl": ("STL", "Steals per game (Totals: this season)."),
        "b_blk": ("BLK", "Blocks per game (Totals: this season)."),
        "b_to": ("TO", "Turnovers per game (Totals: this season)."),
        "b_3pm": ("3PM", "Made threes per game (Totals: this season)."),
        "b_fg": ("FGM-A", "Field goals made and attempted per game (Totals: this season)."),
        "b_fgp": ("FG%", "Field goals made over attempted, this season."),
        "b_ft": ("FTM-A", "Free throws made and attempted per game (Totals: this season)."),
        "b_ftp": ("FT%", "Free throws made over attempted, this season."),
        "sh_pts": ("From PTS", "The share of his fantasy points that comes from his points scored."),
        "sh_3": ("From 3PM", "The share of his fantasy points that comes from his made threes."),
        "sh_reb": ("From REB", "The share of his fantasy points that comes from rebounds."),
        "sh_ast": ("From AST", "The share of his fantasy points that comes from assists."),
        "sh_stl": ("From STL", "The share of his fantasy points that comes from steals."),
        "sh_blk": ("From BLK", "The share of his fantasy points that comes from blocks."),
        "sh_eff": ("From eff.", "The share from makes, misses and turnovers together (field goals and free throws "
                                "made and missed, turnovers): below zero, they cost him points."),
        "gl": ("GL", "Games left this fantasy week that he will play."),
        "nx3": ("Next 3 wks", "Games he will play over Market's Next 3 weeks range (from the week a pickup now "
                              "would join)."),
        "b2b": ("B2B", "Back-to-backs (games on two days in a row) in the rest of this week and the next two."),
        "semis": ("Semis", "Games he will play in weeks 16\u201318, the playoff semifinals."),
        "finals": ("Finals", "Games he will play in weeks 19\u201321, the final and the third-place series."),
        "cup": ("Cup", "Games he will play in weeks 22\u201323, the Cup."),
        "status": ("Status", "His injury tag, or Healthy."),
        "back": ("Back", "When he is expected back, if he is out."),
        "avail": ("Avail %", "How often he plays when his NBA team does, this season with his history."),
        "missed": ("Missed", "His NBA team's games this season, while he was on it, that he did not play."),
        "ilslot": ("IL slot", "\"IL slot\" when he sits in one of his team's IL slots now."),
        "owner": ("Owner", "The manager whose team he is on, or Free agent."),
        "acq": ("Acquired", "How and when he joined his team: kept, drafted, a free-agent add or a trade."),
        "free": ("Free since", "For a free agent: who dropped him and when, or that no team has had him this "
                               "season."),
        "adds": ("Added", "Times a team added him this season (pre-season moves count nowhere)."),
        "drops": ("Dropped", "Times a team dropped him this season."),
        "owners": ("Managers", "How many of the four managers have had him on a roster, all-time (from 2017-18)."),
        "seasons": ("Seasons", "Seasons he was on a league roster (2017-18 on)."),
        "cfppg": ("Career FPPG", "Fantasy points per game on league rosters, every season (2017-18 on)."),
        "bestsea": ("Best season", "His best season on league rosters by FPPG."),
        "kept": ("Kept", "Times he has been kept."),
        "drafted": ("Drafted", "His first draft in the league: by whom and when, with the round once the pick order "
                               "is trusted (2024-25 on)."),
        "arch": ("Archetype", "What kind of fantasy player he is, from his last three NBA seasons and this one."),
        "nbasea": ("NBA seasons", "His NBA seasons on file, 2014-15 on; \"+\" means he played before that too."),
        "nbadraft": ("NBA draft", "His NBA draft year and overall pick (the 2014\u20132026 drafts on file)."),
    },
    "market": {
        "name": ("Player", "The free agent, his positions and NBA team, and any injury tag. Tap his name for his "
                           "card."),
        "fppg": ("FPPG", "Fantasy points per game in his NBA games this season."),
        "l14": ("L14", "Fantasy points per game over the last 14 days."),
        "games": ("Games", "Games he will play in each week shown. A pickup in Monday's window joins that week; "
                           "one claimed midweek joins next Monday."),
        # 5d2 s.4: the range picker's columns and sorts
        "pts": ("Proj pts", "Yahoo's projected fantasy points per game times the games he will play in the range."),
        # Nick, 11-30: the per-game rate beside the total, so a big schedule doesn't hide a better player
        "pfppg": ("Proj FPPG", "Yahoo's projected fantasy points per game: Proj pts before the games multiply it."),
        "total": ("Games", "Games he will play over the whole range (an injury entry, an O tag's next games, OFS "
                           "and a D tag's next game are left out)."),
        "l7": ("L7", "Fantasy points per game over the last 7 days."),
        "l30": ("L30", "Fantasy points per game over the last 30 days."),
        "ovr": ("OVR", "How good he is per game when he plays, on a fixed 40-99 scale."),
        "pot": ("POT", "His keeper value: next season's projected fantasy points per game, on the 40-99 scale."),
        "dur": ("DUR", "Durability: how often he plays when his team does, on its own 40-99 scale."),
        "mind": ("MIN \u0394", "His minutes per game over the last 14 days minus his season's."),
        "avail": ("Avail %", "How often he plays when his NBA team does, this season with his history."),
        "status": ("Status", "His injury tag, or Healthy."),
        "age": ("Age", "His age today."),
        # 5e: the "I'm..." picker's column and filter
        "vtv": ("Value to you", "The points he would add to YOUR team's best daily lineups over this range's "
                                "weeks, swapped for the player whose loss costs you least over those weeks. "
                                "Shown once you pick your team with \u201cI'm\u2026\u201d."),
        "light": ("Plays on my light days", "Free agents with a game on a day YOUR team has 4 or fewer players "
                                            "with a game, in this range. Not the same as \u201cGames on your "
                                            "empty-slot days\u201d (Team \u203a Schedule's link), which counts "
                                            "days with an empty starting slot."),
    },
    "standings": {
        "team": ("Team", "The team, ranked by the regular-season standings: record, then head-to-head, then "
                         "points."),
        "wl": ("W-L", "Wins and losses this regular season; a tied week counts as half a win."),
        "pf": ("PF", "Points for: the team's fantasy points this regular season."),
        "strk": ("Strk", "The current streak: W3 is three wins in a row. A tied week ends a streak."),
        "title": ("Title odds", "The chance this team finishes first in the regular season and is League "
                                "Champion, with its change since the run before. Tap it for the chart."),
    },
    "mgr_seasons": {          # MC2: the manager card's Career > Season by season (reviewer, 11-25)
        "season": ("Season", "The league season, with his team's name that season."),
        "fin": ("Finish", "His regular-season finish; a star marks a League Championship."),
        "wl": ("W-L", "His regular-season weeks won and lost; a tied week counts as half a win."),
        "ppw": ("Pts/wk", "His points a regular-season week, with the gap to the league's average under it. "
                          "The seasons before 2017-18 have standings only, so no points."),
        "po": ("Playoffs", ("His playoffs that season: Won, Final (lost the final), Semi (lost a semifinal), none held "
                              "(no bracket was played) or so far (this season).")),
    },
    "alltime": {
        "team": ("Team", "The manager and his team today, over every season with records."),
        "wl": ("W-L", "Every regular-season week, won and lost; a tied week counts as half a win."),
        "pf": ("PF", "Points for, every season with Yahoo data (2017-18 on)."),
        "titles": ("Titles", "League Championships: first in the regular season."),
        "playoff": ("Playoff", "Playoff titles: the bracket's winner."),
    },
    # 4c7 B: History > All-time > Trophy case (modules/trophy_case), finished seasons
    "trophy": {
        "team": ("Manager", "The manager and his team today."),
        "league": ("League", "League Championships: first in the regular season, the league's champion. Every "
                             "season with records, 2014-15 on."),
        "playoff": ("Playoff", "Playoff titles: the bracket's winner. Every season with records."),
        "cup": ("Cup", "Cups won (weeks 22-23, from 2026-27; the winner keeps a 6th player next season)."),
        "mvp": ("MVP", "MVPs: his player had the most PAR that season, counted for the manager he scored the most "
                       "for. 2017-18 on."),
        "pickup": ("Pickup", "Best pickups: the free agent he added gave him the most PAR. 2017-18 on."),
        "roy": ("ROY", "Rookies of the Year: a first-year NBA player with the most PAR, counted for the manager "
                       "he scored the most for. 2017-18 on."),
        "trade": ("Trade", "Trades of the Year he won: the biggest PAR gap, picks estimated. 2017-18 on."),
        "improved": ("MIP", "Most improved: the season's biggest rise in fantasy points per game over the player's "
                            "usual level, counted for the manager he finished with. 2017-18 on."),
        "lineup": ("Lineup", "Lineup manager of the year: the most seats filled (the share of all his daily starting "
                             "seats, 10 a day, holding a player whose team played). "
                             "2017-18 on."),
        "draft": ("Draft", "Draft of the year: the most PAR from the players he drafted, keepers apart. 2017-18 "
                           "on; 2018-19 has no draft list."),
        "waiver": ("Waiver", "Waiver king: the most PAR from all of his pickups. 2017-18 on."),
        "bust": ("Bust", "Busts of the Year: a player he drafted or kept fell furthest short of expectation. Kept "
                         "apart, not an honour."),
        "unlucky": ("Unlucky", "Unluckiest seasons: the most losses in weeks his score beat the league median. "
                               "Kept apart, not an honour."),
    },
    "draft": {
        "pick": ("Pick", "Round and pick, as Yahoo recorded the draft (2024-25 on: earlier pick orders aren't "
                         "reliable)."),
        "player": ("Player", "Who was drafted, and by which team; keepers sit in the last rounds."),
        "pick_player": ("Pick and player", "Round and pick, as Yahoo recorded the draft, then who was drafted and by "
                                           "whom. K: a keeper; keepers sit in the last rounds."),
        "grade": ("Grade", "The pick's points against what its slot usually gives, plus credit if he was kept the next "
                           "season, as a letter against every graded pick. Keepers aren't graded."),
        "points": ("Points", "His points that regular season in the starts he made for the manager who drafted him."),
        "games": ("Games", "The games those points came from: his starts for the manager who drafted him."),
        "vs_slot": ("Vs slot", "His points above or below what a pick at that slot usually gives."),
        "proj": ("Vs projection", "His points in every NBA game over the fantasy regular season, against Yahoo's "
                                  "preseason projection for his team's games in the same days (so far, while the "
                                  "season runs). Missed games count against him. 2026-27 on."),
        "kept": ("Kept next season", "Whether anyone kept him for the next season, and the round he cost to keep. "
                                     "Pending until those keepers are chosen."),
        "then": ("Then", "His OVR when that season started, on the fixed 40-99 scale (\"Wk 2\" when he was first "
                         "rated a week in)."),
        "now": ("Now", "His OVR today."),
        "deadline": ("Deadline", "His OVR at that season's trade-deadline point."),
    },
    # TS2: Team > Stats' tables
    "tstats": {
        "stat": ("Stat", "The team stat in that row. Tap its name for what it means."),
        "team": ("Team", "Each team's value for the stat; the leader is bold, by the stat's own direction (fewest "
                         "for points lost, blunders or out rate)."),
        "group": ("Group", "The position group: G (guards), F (forwards) or C (centers), one per player by his "
                           "eligibility."),
        "points": ("Points", "What your starters in that row scored, in games they played."),
        "starts": ("Starts", "Starts by players in that group."),
        "per_start": ("Per start", "That row's points divided by its starts."),
        "share": ("Share", "That row's share of your starters' points."),
        "cat": ("Category", "A scoring category (points, rebounds, assists, steals, blocks, threes, turnovers; "
                            "makes and misses), from starts played. This season only."),
        "day": ("Day", "The day of the week, on the league's clock."),
        "day_avg": ("Average points", "Your average points on that day of the week, every logged week."),
    },
    "last5": {
        "day": ("Day", "The day of the game."),
        "opp": ("Opp", "His NBA team's opponent that day; @ is away."),
        "fp": ("FP", "His fantasy points in that game; INJ when he was out."),
        "min": ("MIN", "Minutes he played in that game."),
    },
    "career": {
        "season": ("Season", "A season he was on a league roster (2017-18 on)."),
        "gp": ("GP", "Games he played on league rosters that season."),
        "fppg": ("FPPG", "Fantasy points per game on league rosters that season."),
        "total": ("Total", "His fantasy points on league rosters that season."),
        "with": ("With", "The managers he played for that season."),
    },
    "compare": {
        "ovr": ("OVR", "How good he is per game when he plays, on a fixed 40-99 scale."),
        "pot": ("POT", "His keeper value: next season's projected fantasy points per game, on the 40-99 scale."),
        "dur": ("DUR", "Durability: how often he plays when his team does, on its own 40-99 scale."),
        "fppg": ("FPPG", "Fantasy points per game this season."),
        "l14": ("L14", "Fantasy points per game over the last 14 days."),
        "min": ("MIN", "Minutes per game this season."),
        "avail": ("Avail %", "How often he plays when his NBA team does, this season with his history."),
        "g3": ("Games, next 3 wks", "Games he will play over the next 3 fantasy weeks."),
        "keep": ("Keep %", "The chance he is one of his team's keepers next season; none for a free agent."),
        "age": ("Age", "His age today."),
        "scoring": ("Scoring", "Fantasy points per game from his points, ranked among rostered players."),
        "shooting": ("Shooting", "Fantasy points per game from his made threes, ranked among rostered players."),
        "playmaking": ("Playmaking", "Fantasy points per game from his assists, ranked among rostered players."),
        "rebounding": ("Rebounding", "Fantasy points per game from his rebounds, ranked among rostered players."),
        "steals": ("Steals", "Fantasy points per game from his steals, ranked among rostered players."),
        "blocks": ("Blocks", "Fantasy points per game from his blocks, ranked among rostered players."),
        "efficiency": ("Efficiency", "Fantasy points per game from makes, misses and turnovers: high means he "
                                     "shoots well and rarely turns it over."),
        "consistency": ("Consistency", "How steady his games are: the smaller the swings around his average, "
                                       "the higher."),
        "schedule": ("Schedule", "His NBA team's games over the next 3 fantasy weeks, ranked."),
    },
    "grid": {
        "week": ("Week", "Games each player will play in that fantasy week; tap a cell for the days and who "
                         "starts."),
        "idle": ("Idle", "Games this week by players who sit: more than 10 of the team's healthy players have "
                         "a game that day (an overflow day), or a position can't seat them."),
        "total": ("Total", "Games over the weeks shown."),
    },
    # 5d2 s.1: Team > Schedule
    "sched": {
        "week": ("Week", "The rest of this fantasy week, next week and the week after. Week 7 (and 17) is one "
                         "fantasy week of 14 days."),
        "starts": ("You", "Startable games: games your team can actually start, after the daily 10, players in IL "
                          "slots and players who are out. Under it, the games your players will play."),
        "avg": ("League avg", "The four teams' average startable games that week. A range means a Q-tagged "
                              "player's next game is uncertain."),
        "rank": ("Rank", "Your place among the four teams by startable games that week."),
        "opp": ("Opponent", "That week's opponent, his startable games and your edge in games. A playoff or Cup "
                            "week's opponent shows once the results that decide it are in."),
    },
    "sgrid": {
        "player": ("Player", "Who is on your roster that week, his positions and NBA team, and why he is out or "
                             "in an IL slot. Rows from next week on count the pending group-chat moves."),
        "day": ("Day", "One day of the week. Gold: a light day (4 or fewer of your players have a game). Dark: "
                       "an overflow day (more than 10). ~ an estimated day; \u2020 out tonight on the NBA's "
                       "injury report."),
        "g": ("G", "Games he will play that week (not out, not in an IL slot)."),
        "s": ("S", "Of his games, how many fit your daily lineup of 10: the engine's exact fill, best "
                   "projected players first."),
    },
    "splay": {
        "player": ("Player", "Who is on your roster as it will stand next week; IL slots last. Team startable: "
                             "the team's startable games each week; Stage total: over the whole stage."),
        # R2b (Nick 12-13): one column per week under its stage; the weeks are the config's, on the headers
        "semis": ("Semifinals", "Games he will play in each week of the best-of-3 semifinals (his injury entry "
                                "and tags applied)."),
        "finals": ("Finals", "Games he will play in each week of the final and the third-place series."),
        "cup": ("Cup", "Games he will play in each week of the Cup."),
    },
    # BX1: the matchup box score's player table and its Absences table
    "box": {
        "name": ("Player", "Starters: his starts this week (or tonight). Bench: his games on the bench. Did not "
                           "play: no game played. Tap his name for his card."),
        "fpts": ("FPTS", "Fantasy points in those games. The Starters' FPTS add up to the team's score."),
        "gr": ("GR", "His grade: his points against his projection over the games he started (the rule is in "
                     "the Box's i). On the bench: blunder or overflow instead."),
        "pm": ("+/\u2212", "His points minus his projection over the games he started. The total is the team's vs "
                          "proj, as on the matchup card."),
        "g": ("G", "Games in that section: starts, or games on the bench."),
        "min": ("MIN", "Minutes played in those games."),
        "pts": ("PTS", "Points scored."),
        "reb": ("REB", "Rebounds."),
        "ast": ("AST", "Assists."),
        "stl": ("STL", "Steals."),
        "blk": ("BLK", "Blocks."),
        "tpm": ("3PM", "Threes made."),
        "to": ("TO", "Turnovers."),
        "fg": ("FG", "Field goals made-attempted."),
        "ft": ("FT", "Free throws made-attempted."),
    },
    "box_line": {
        "day": ("Day", "That day's fantasy points for each team; the day's winner bold. A dash: the day isn't "
                       "banked yet (tonight's games arrive with the 12:01 AM run)."),
        "tot": ("Tot", "The score so far: the days added up."),
    },
    "box_abs": {
        "missed": ("Missed games", "Roster games a player didn't play (hurt, resting or otherwise out), bench "
                                   "included."),
        "lost_starts": ("Starts lost", "Missed games he'd have started: he'd have been in that day's best "
                                       "lineup had he played."),
        "lost_points": ("Points lost", "What those starts would have added: the day's best lineup with him "
                                       "back, minus without."),
        "il": ("IL games", "Games by players in IL slots."),
        "dead": ("Dead starts", "Starters who didn't play (hurt, resting or otherwise out)."),
    },
    # 5d2 s.2: Matchups > Next week, before its opponents are set
    "nextwk": {
        "team": ("Team", "Each team, with its chance of each regular-season seed."),
        "seed": ("Seed", "The chance this team finishes the regular season in that place, from the title-odds "
                         "simulation: 1 v 4 and 2 v 3 in the semifinals."),
    },
}


def column(table: str, key: str) -> tuple:
    """(name, definition) of one table column. RAISES KeyError for one
    with no entry: every header has a definition."""
    if table not in COLUMNS or key not in COLUMNS[table]:
        raise KeyError(f"no column definition {table}|{key}: add it to modules/hub_v2/infotips.COLUMNS")
    return COLUMNS[table][key]


def columns_flat() -> dict:
    """{"table|key": [name, definition]}: the page's one copy (#v2-coldefs).
    R4a (rule A.6): a Players column's definition ends with why its cell is a
    dash (pcols.WHY, the one copy of those words)."""
    from .pcols import WHY
    out = {f"{t}|{k}": list(v) for t, cols in COLUMNS.items() for k, v in cols.items()}
    for k, why in WHY.items():
        if f"players|{k}" in out:
            out[f"players|{k}"][1] += f" A dash when: {why}."
    return out
