# Fantasy Basketball Hub

I’ve played fantasy basketball with the same three friends since our freshman year of high school. This is our 12th season. Safe to say, at this point, we’re all committed.

For years, I’d spend Monday mornings writing in my notebook, projecting my team’s next fantasy matchup. I’d count up starts, multiply by everyone’s averages, go fishing through Google and Twitter for news on various injuries, and try to work out who the best players available on the waiver wire were for both my team and my opponents. It was useful, but rudimentary, and more importantly, slow.

Last season, I started getting some of our league’s data into a spreadsheet by taking screenshots of each team’s lineup card and copying the values into an Excel file. That turned into a few simple Python scripts, then a weekly newsletter I sent out to my league-mates, then a fully functional simulation engine, and now a private site that updates itself and is used by the four of us daily.

This project has been lots of fun to work on, but it has also taught me a lot about working with data. I learned to work with APIs, build automation pipelines, use Git, and run things in the cloud, all because I needed to for this project. I learned to write code in Python and HTML, and over time, learned to manage and instruct AI agents as they wrote code, which grew increasingly complex to match my increasingly ambitious ideas. Which raises a question that I’ve gotten from pretty much everyone I’ve shown this project to...

Does any fantasy league really need all of this? The answer, of course, is no. Yet, here it is.

The hub that we use is locked behind a password, but I’ve made a [**demo version with a made-up league**](https://nickrolen.github.io/fantasy-newsletter-engine/demo/) to click around in.

## What it does

There are three parts to it, and they all read from the same numbers.

**The hub** is the site we actually use. It has the week’s matchups with (almost) live win chances, everyone’s odds of winning the league, the best pickups for each team, a card for every player, a record book that goes back to 2017, and lots more. It rebuilds itself every night and checks for injury news and roster moves during the day.

**The GMs** are chat assistants, and everyone in the league has one. It can look up anything on the hub, and you can ask yours who to pick up, or what a trade would do to both teams, and it runs the simulation and tells you. It knows your roster and it only works for you.

**The newsletter** still goes out every week, because that’s where all of this started. These days it writes its own first draft. Then I quickly read it, ask for changes, and approve it.

## How it works

Here’s what happens on a normal night, while I’m asleep:

1. **It collects everything.** Rosters, box scores and injury tags come from Yahoo, and the NBA’s own injury report fills in the rest.
2. **It decides who’s likely to play.** Each player gets a chance of playing in each game, based on his tag, the news, and how often he usually misses.
3. **It plays out the season 50,000 times.** Every run sets legal lineups, draws a score for each player, and follows the standings all the way through the playoffs.
4. **It tries out moves.** The same season gets played with and without a pickup, with the same luck in both, so whatever’s different came from the move.
5. **It locks the page and publishes it.** The new hub is encrypted before it goes up, so what’s sitting on the internet is gibberish without our password.

**Python does the math and AI does the writing.** Early on, I let a chatbot copy numbers into my spreadsheet, and it made mistakes constantly. So now the AI never works out a statistic. It gets handed finished numbers, and before a newsletter goes out, a script checks what it wrote against where the numbers came from.

**Built with:** Python, HTML, CSS, JavaScript, GitHub Actions, Cloudflare Workers, the Yahoo Fantasy API and the Claude API.

## Do the numbers hold up?

It’s easy to build something that prints a confident percentage. It’s harder to know if the percentage means anything. For the big questions, I write down the test and what counts as passing before I look at any results.

| Question | What the test showed |
|---|---|
| Can it predict a player’s scoring? | Better than the obvious ways. Predicting the rest of last season for 49 players, a mix of Yahoo’s projection and the player’s own average missed by 3.4 points a game. Yahoo alone missed by 3.8, and the average alone by 5.1. |
| Is its advice any better than a simple rule? | Yes, on last season. Over 19 replayed Mondays, its pickups gained 81 points each over the next two weeks. Picking whoever plays the most games gained 23. The engine has changed a lot since that test. |
| Can it tell who we’ll keep? | Mostly. By the end of a season, it picks 121 of our 144 past keepers, on years it wasn’t trained on. |
| Are the betting lines any good? | I don’t know yet. Last season’s favorites went 6-6 in the lines I checked. There haven’t been enough weeks this season to say either way. |

Plenty of ideas have failed, too. I was confident that knowing a player’s minutes would make our player rating metric better, and it didn’t help enough to tell apart from luck. A score I made for each team’s future keepers did worse than a simple average, so nobody ever saw it.

## What I learned

When I started, I’d never used GitHub, connected to an API, or set anything up to run without me sitting there. This was the first project where I did most of that, and I’m glad it was something low-stakes, because I got to break things and figure out why.

- **Do it by hand first.** I projected matchups in a notebook for years before I automated any of it, so I knew what the answers were supposed to look like. That’s how I caught a lot of the early mistakes.
- **Being wrong is quieter than you’d think.** At one point, players with accents in their names were worth zero in my simulations, Nikola Jokic included. Nothing crashed. The numbers just came out off. Most of the checks in here exist because of something like that.
- **Working with AI agents is its own skill.** They write most of the code now. My job is deciding what to build, explaining it clearly, checking the results, and saying no when something isn’t as interesting or useful as I thought it would be.

## Looking around the code

This is built around our league and its rules, so it isn’t something you can download and point at your own. You’re welcome to read it, borrow from it, or tell me what I could do differently.

| Folder | What’s in it |
|---|---|
| [`modules`](modules) | The engine: projections, simulations, advice, and the pages of the hub |
| [`scripts`](scripts) | What runs each night and each week, plus the back-tests |
| [`deploy`](deploy) | The GM chat, and the instructions for the nightly runs |
| [`tests`](tests) | More than 7,600 automatic checks |
| [`data`](data) | League history and NBA schedules |

The [changelog](CHANGELOG.md) tells the story of how it got here.

MIT License. Data comes from Yahoo Fantasy, the NBA and Basketball Reference.

*Nick Rolen*
