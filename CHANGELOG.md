# Changelog

## Before Git

I was taught that, when you want to automate a process, you should first make sure the workflow is sensible and practical to carry out yourself, by hand. Thankfully, before I built this project, that’s exactly what I did - for over a decade. During a typical fantasy basketball season, I spent many Monday mornings filling out a page or two in one of my notebooks, counting starts, multiplying by averages, measuring player point distributions, checking the internet for injury updates, and trying to guess how my next matchup would go. It worked on a rudimentary level, but it took forever, and once the week was over, those pages became pretty much useless.

What I really wanted was our league’s data in a file that I could analyze and manipulate. In October 2025, I started that process the only way I knew how. Every day, I’d open my fantasy app and take four screenshots, one for each team’s lineup card, bench included. I’d use my phone to copy the text out of the screenshots and paste it into a spreadsheet. Eventually that became two files: one with everybody’s full lineups, and one with just the guys who actually played.

Those two files were the whole project for a while. The idea was a stats report that would land on my desk every Monday morning and help me make decisions for the week. The newsletter came out of that. The first issue went out in week 1 of last season. It was a PDF, three or four pages long, with matchup summaries, power rankings, and not much else.

At some point, I got tired of all the copying and pasting, so I started handing the screenshots to an AI chatbot and having it fill in the spreadsheet for me. It made mistakes constantly. That turned out to be a useful finding, because it taught me not to trust chatbots with numbers. I started writing Python scripts to do the math instead, and I learned how to connect to Yahoo’s API from a YouTube video.

The rest of last season went the same way every week. I’d have an idea, build it, and find a spot for it in the newsletter. By the end of the year, the newsletter had a record book, a stats section, simulations and betting lines, and it was way more than a newsletter. That’s about when I figured I should put it on GitHub.

## February 2026

### February: Python takes over the math

One script started building every table for the newsletter ahead of time, so the chatbot had nothing left to calculate. It just had to write. I also added a record book, a way to measure who’s been lucky, and a guide to what each draft pick is really worth.

## March 2026

### March 24: The first playoff simulator

Playoffs were coming, so I taught the computer to play out the bracket thousands of times and tell us everyone’s chances. If a series was already underway, it kept the real results and only simulated what was left.

## June 2026

### June 11 to 12: The project goes on GitHub

This is where the official history starts. I’d never used GitHub before, so the whole thing went up as one giant first commit. The next day it got its first 28 automatic tests.

<details>
<summary>The code behind it</summary>

- The first commit ([`a50999c`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/a50999cde15d1ecb8c82d46d12b4d9ef279b5f8f))
- Fixes to the stats, and the first 28 tests ([`b4b6213`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/b4b621363f8721d30ee4858255efd0c37aabe5e7))

</details>

## August 2026

### August 18: Were the betting lines any good?

The newsletter had been printing betting lines for weeks, and I’d never checked whether they were right. So I did. The favorites went 6-6, and the projections ran about 7% too high. It wasn’t great, but at least now I knew.

<details>
<summary>The code behind it</summary>

- Collect every published line and its result ([`38a593b`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/38a593b6386a82e64ef8c946724ffa999b4f5a18))
- Score the lines and draw the chart ([`b1faffd`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/b1faffd61ef585cd056f9d633832595b3fa19e54))

</details>

## September 2026

### September 1 to 22: Yahoo locks me out, then lets me back in

Seven weeks before the season, I found out the engine couldn’t get any data from Yahoo anymore. At first I thought I’d broken something. I hadn’t. They’d changed their policy, so I had to apply for access like everybody else. While I waited, I closed the books on last season without Yahoo. Access came back three weeks later.

<details>
<summary>The code behind it</summary>

- Work out that it was a policy change, not a broken app ([`1dbea84`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/1dbea84ded4196bdaa23fe2bcffc142133f932c2))
- Apply for access ([`c560a11`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/c560a11eb7d697d4e669d33081980b1b6156c18e))
- Reset for the new season ([`0ac49cd`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/0ac49cd69c0c61927d97c3a642b96f45946b069f))
- Access restored ([`3d7b745`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/3d7b74562a7060c6bfd73f27e7b4847bcdac474b))

</details>

### September 21: A new season format

We changed the rules this year. The regular season is 15 weeks, the playoffs are best-of-three, and then there’s a Cup at the end, where the winner gets to keep an extra player. That sounds simple enough, until you find out how many places in the code quietly assumed it would always be last year’s format.

<details>
<summary>The code behind it</summary>

- Teach the engine the new format ([`e312b3c`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/e312b3c1878e8a5e5ebef1ccf6a8e741bddeb00a))
- Stop assuming every season has the same shape ([`8b94d23`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/8b94d23c5ae4d0ba490a7b67c7b1b34bfb713544))

</details>

### September 25 to October 1: No more pasting, and a bad bug

I used to copy everyone’s projections out of Yahoo by hand. Now a script goes and gets them. While I was in there, I found out that players with accents in their names were worth zero in the simulations. Nikola Jokic, maybe the best player in the league, was worth zero.

<details>
<summary>The code behind it</summary>

- Fetch the projections from Yahoo ([`e58edf3`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/e58edf355fa8487ffe0718aa9193799864ea5802))
- Make every name lookup handle accents ([`0899f98`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/0899f98baa44f2d637628fdd07fd4b7ea2b6f4e2))

</details>

## October 2026

### October 6 to 29: The first advice engine fails its own test

I built something that suggests waiver pickups and trades. Before turning it on, I set a bar it had to clear, and it didn’t clear it. I ran the test again two weeks later and it failed again. By the end of the month I put it in the newsletter anyway. It got rebuilt from scratch in November.

<details>
<summary>The code behind it</summary>

- The first waiver and trade engine, not switched on ([`2e82f48`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/2e82f48a7515c5c4e66f18b8214310b6da1c60e8))
- Test it again: still a fail ([`25f4c77`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/25f4c776ae5de1ae71e6aa6c213f12459125c391))
- Put it in the newsletter anyway ([`6ae013f`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/6ae013f168c4c4e1b6e19f3d9090f52ccf1ff69d))

</details>

### October 7 to 8: The newsletter gets a fact checker and a voice

A new script reads each draft and traces every number back to where it came from. I ran it on last season’s newsletters and it found two math errors that I’d already sent to everyone. The newsletter also got a written voice, so it stopped sounding like a different person every week.

<details>
<summary>The code behind it</summary>

- The fact checker ([`27fce6c`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/27fce6c03251752aafcfac85c508c74efb8822fd))
- The voice ([`bfd127d`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/bfd127dc6880e755a592838be9cc6c8638946040))

</details>

### October 13: Every table has to add up

Two standings tables from past seasons had been printed wrong, and nobody caught it until I went back and looked. Now, every table on the page gets checked before it can go out. If the numbers don’t add up, the page doesn’t get built.

<details>
<summary>The code behind it</summary>

- Check every table, and stop the build if one is wrong ([`e277626`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/e277626bbcff451dbe9dbb1897140126157d59dd))

</details>

### October 19 to 22: The simulations grow up

The season started, and the engine had some growing up to do. Injuries now come in stretches, because that’s how they really happen. Lineups have to follow the position rules. And a betting line can move in the middle of the week as games get played.

<details>
<summary>The code behind it</summary>

- Injuries come in stretches ([`93c1f51`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/93c1f51058c4c300a5eb5086c9e6f168a463c343))
- Lineups have to fit the slots ([`096f93f`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/096f93f9d81d6b12748d3756f4fd35cdd578896d))
- Lines move during the week ([`3c124ca`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/3c124cab5ace3b47f030f223f1abe55d301661f1))
- The season odds use the same engine as the weekly lines ([`1d7c2e6`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/1d7c2e6d2934a49fa02ca4eb6dd0cb97bece290d))

</details>

### October 28: The engine admits it could be wrong

A simulation can account for a good night or a bad night, but what if it’s just wrong about how good a player is? Now it allows for that. Everyone’s odds got a little less certain, which is more honest.

<details>
<summary>The code behind it</summary>

- Let the projection itself be wrong ([`66e09b1`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/66e09b1fcce8c8919ae263037e2a86b3f6543a60))
- Blend projections and results smoothly ([`ccc2055`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/ccc20551c8b54b41bac5823782e566ce9f54df65))

</details>

### October 29 to 30: Who gets kept?

Each of us keeps a few players every year, and guessing who is half the fun. I went back through every keeper decision the four of us have ever made and built a model that learns from them. By the end of a season, it gets 121 out of 144 right.

<details>
<summary>The code behind it</summary>

- Learn from the league’s own decisions ([`d766e36`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/d766e369b46d860a0da3e5c7b0326921ac23c716))
- Use it everywhere ([`9426800`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/942680047cc4099432467c14d7c16eacda3c6982))

</details>

### October 30: Issue 1

The first newsletter of the new season went out.

<details>
<summary>The code behind it</summary>

- Issue 1 ([`73fa35b`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/73fa35bd300cc7b6841fa49c84651bba1259dafb))

</details>

## November 2026

### November 1: The league’s data goes private

Up to now, this season’s data only lived on my laptop. I moved it into its own private home online, so the hub could run without me. The code stayed public.

<details>
<summary>The code behind it</summary>

- Move the league’s data to a private repo ([`6275c57`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/6275c57a1f08c56b0b8599fbad31135987e1e4f7))

</details>

### November 3 to 4: The hub goes live

The newsletter finally has a home. The hub is a private site that rebuilds itself every night, so nobody has to wait for Monday to see where things stand, and I don’t have to run anything for it to happen. It’s locked behind a password, because our league’s business is our league’s business.

<details>
<summary>The code behind it</summary>

- The encrypted page ([`8837bf6`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/8837bf609cd17b4c2511b9148be6adc9064de1da))
- The nightly run, by hand ([`1732bef`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/1732befae44e17b4c6ad1cb6e40fc57b17bb98b5))
- The nightly run, by itself ([`858a87c`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/858a87cb59370c6e72fc96b9999230c3c2e4614b))

</details>

### November 5 to 10: The group chat counts

In our league, you can claim a player in the group chat during the week, and the move gets made on Monday. That was all on the honor system. Now the hub keeps a ledger, so everyone can see who’s been claimed and how many moves they have left.

<details>
<summary>The code behind it</summary>

- The ledger ([`ee079a8`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/ee079a8e2cbe63b5f07a5b8e170498fea2245a0b))
- Count everyone’s moves from it ([`c9d4008`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/c9d4008e01ff94ab04b0fdae9c03806517a6aa85))

</details>

### November 11: The hub stops waiting for midnight

I can now enter a move or an injury from my phone, and the hub updates itself a few minutes later. It also checks for injury news every afternoon.

<details>
<summary>The code behind it</summary>

- Entries from my phone ([`fca1d7a`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/fca1d7a64c25ffe12cc3606970a5e612d8105961))
- Injury checks during the day ([`eb424e6`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/eb424e66973976709f5a812dac3f0aff5980fd28))

</details>

### November 12: Player cards

Tap on any player’s name, anywhere on the hub, and you get his card. It has his stats and his chance of being kept.

<details>
<summary>The code behind it</summary>

- Player cards ([`e52b9b8`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/e52b9b809e7a1ebdb83227ef0c97d85b7a856097))

</details>

### November 18: Advice reaches the hub

The rebuilt advice engine started showing everyone their best moves. I replayed last season with it, and its pickups gained more than three times as many points as picking whoever had the most games.

<details>
<summary>The code behind it</summary>

- The new engine, and the replay of last season ([`a8a3150`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/a8a3150e7aa6982a1e15852ede9e4fe95e915522))
- Turn it on ([`0c5523c`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/0c5523c79fbb62f2f798bcb06ccc4782cb7e6583))

</details>

### November 19 to 21: Players get ratings

Every player got an overall rating and a potential rating, like in 2K. They’re built on his last few NBA seasons, so one hot week won’t turn anybody into a superstar.

<details>
<summary>The code behind it</summary>

- Ratings on the hub ([`f0451a2`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/f0451a249a542ef8c93782623d2bb80dbabad661))
- Base them on his NBA seasons ([`dafe97e`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/dafe97e479adfd91ffe71bfd649c9eb14aa5e82a))

</details>

### November 20: The second hub replaces the first

The first hub was live for 16 days. It worked fine, but it looked like a first try. The new one has a real design, and a page for every team.

<details>
<summary>The code behind it</summary>

- Switch to the new hub ([`60ea53b`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/60ea53b227a99185c6af7af21bda1064698179c3))

</details>

### November 20 to 22: Awards and a trophy case

There are now races for MVP, best pickup, rookie of the year, and bust of the year, updated every week. I also went back and handed out awards for our past seasons.

<details>
<summary>The code behind it</summary>

- This season’s award races ([`1c70c5c`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/1c70c5c69fa14271e33b801c211068ecb5524471))
- Past seasons, and the trophy case ([`de8e0bc`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/de8e0bc121bfc08182c185cd924f968690241604))

</details>

### November 27: Following the money

The hub now shows what each finish is worth to each of us, and how likely it is.

<details>
<summary>The code behind it</summary>

- The money page ([`5a469cc`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/5a469cc1d1d9f3b54e16a16170c4434e686599fc))

</details>

### November 30: Box scores and team stats

You can go through any matchup night by night and see who won it for you, or who didn’t. There’s also a page of team stats for every season back to 2017-18.

<details>
<summary>The code behind it</summary>

- Box scores ([`1065b06`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/1065b06bbaf3e9310bd539d225197a4d09680d22))
- Team stats ([`985f2be`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/985f2bebaefa6771fec3c7a6701870ecb1be9eed))

</details>

## December 2026

### December 1 to 3: The GMs show up

The hub got a chat assistant that knows your team. You can ask it who to pick up, and it’ll run the numbers on a move before it answers. Every manager’s GM works only for him.

<details>
<summary>The code behind it</summary>

- The chat ([`14ae1a9`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/14ae1a9b392af4fb4e23e427c29c56ff531ed7e5))
- Let it price moves ([`d5b8a20`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/d5b8a201394b7d462a56a9ad663c37c658ef7dc7))

</details>

### December 2: An idea that didn’t make it

I tried to boil down each team’s future into one keeper score. When I tested it on past seasons, it did worse than a simple average. So it’s sitting in the code, and nobody ever saw it.

<details>
<summary>The code behind it</summary>

- Build it, test it, leave it off ([`0f8fe3f`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/0f8fe3fd80c07f79ac959a2f9782e20ead1a9db4))

</details>

### December 7: The newsletter gets a makeover

The newsletter was starting to look old next to the hub, so it got the same design. I also redid the older issues to match.

<details>
<summary>The code behind it</summary>

- The new design ([`9d52e30`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/9d52e30c5cd0cacc7f79048da1bba21f4b175073))
- Redo the first six issues ([`f725f32`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/f725f32f2d08e7aaa3c92da99f26d56d419d96c0))

</details>

### December 8: The newsletter writes its own first draft

I used to put every issue together myself. Now, a draft shows up on its own. I read it, tell it what to fix, and approve it.

<details>
<summary>The code behind it</summary>

- The first draft, the fact check and the approval ([`55a9923`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/55a99237b3b36ce802435d4b6a91ca7cd564a648))

</details>

### December 8: Trades get priced, and an idea fails

You can now ask your GM what a trade does to both teams: title odds, money, and how likely everyone is to be kept. I also tested whether knowing a player’s minutes would make our player ratings better. I was pretty sure it would. It didn’t help enough to tell apart from luck, so the ratings stayed the way they were.

<details>
<summary>The code behind it</summary>

- Price trades ([`4b95271`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/4b95271e4b565e8994f17d24b522f24dad2b1e2f))
- Test minutes in the ratings: a fail ([`c13718d`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/c13718d5e5901334577ea2093e7fadf98556e3a7))

</details>

### December 9 to 19: Something else reads the injury news

I’d been looking up injuries and entering them by hand. Now an AI reads the news each night and hands me cards to approve, with its sources. The rules are strict: no source, no date, and it has to prove that it found the newest report.

<details>
<summary>The code behind it</summary>

- Draft the entries ([`11ddf1a`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/11ddf1ac1390fd7272e144ddd3792c700085e5ec))
- Make sure nobody gets missed ([`dbd017d`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/dbd017d1f1381909b59a5d655a4e2c59c3901ad6))
- Prove the news is new ([`2554c24`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/2554c243d88f864092d931f4f77907d48d258623))

</details>

### December 14 to 16: Trades and drafts get graded

Every past trade and recent draft now has a letter grade. The grades compare them with everything else our league has done, so an A means it was one of our best.

<details>
<summary>The code behind it</summary>

- The grading ([`9b897cd`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/9b897cdd1c470982ba600128ec658643008e1df4))
- Grades on the hub ([`2dfd92f`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/2dfd92f70bc41871b5f169b53bbe85ba967325b1))

</details>

### December 21: The record book is rebuilt

The record book had gotten messy, so I took it apart and put it back together. It has six sections and 70 lists, and when somebody breaks a record, the hub tells everyone.

<details>
<summary>The code behind it</summary>

- The new record book ([`cf140bf`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/cf140bfe81948e6da2b311a8b03e59cc87bb556b))

</details>

### December 21 to 22: Advice becomes a plan

Advice used to give you one move at a time. Now it gives you a whole plan, with the names of who to add, who to drop, and when. It also stopped expecting players to come back from a long injury at full speed, because they don’t.

<details>
<summary>The code behind it</summary>

- Whole plans ([`eb5f6d2`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/eb5f6d23ad50d6cce3b20c38c7095685b44fd3a6))
- Ease players back in ([`c532867`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/c53286754fe7a56a0b4d16a1f49a1707e92c2575))

</details>

### December 23 to 24: The bug hunt

I stopped adding things and went looking for what was broken. The search turned up 108 findings. The most embarrassing one was that five players, Jokic again included, had been priced all season as if they hadn’t played a game. It was the accents. Again.

<details>
<summary>The code behind it</summary>

- The five players with accents ([`911bc1a`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/911bc1ad9a10e2ccdd290dd792dfae141b409b46))
- Everything else ([`06558da`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/06558dacde0663caa8ce9d74b36571ce992528e9))

</details>

### December 26: What is he worth to you?

A player who’d help my team might be useless to yours. So now, every player has a value for each team in particular, and you can tap on it to see the math.

<details>
<summary>The code behind it</summary>

- Value to you, and a new player card ([`243ceaf`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/243ceaf84bec595eddc12406792e52d7a9892783))

</details>

### December 28: The GMs learn to argue

One of the guys told his GM that a player’s fourth game wouldn’t count because his lineup was already full that night. He was right, but instead of explaining what the pickup really added, the GM just gave in. Now the GMs talk about how many starts a move adds, and they check the numbers before they back down.

<details>
<summary>The code behind it</summary>

- Starts, not games, and check a correction first ([`5654fa4`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/5654fa46e9089a97015de9b9da4150032c5ba53a))

</details>

### December 29 to 30: Two small fixes that matter

A player’s projection now counts every NBA game he’s played, and not only the ones he started for one of us. And the injury cards stopped treating “questionable for Wednesday” as if it meant “back on Wednesday.”

<details>
<summary>The code behind it</summary>

- Count every NBA game ([`c997f17`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/c997f17e62dadedbbb2c1f95dbb6b5aeb0059c09))
- Fix the injury cards ([`3bad71c`](https://github.com/nickrolen/fantasy-newsletter-engine/commit/3bad71c903db80b1155112653abc82535f585d2e))

</details>
