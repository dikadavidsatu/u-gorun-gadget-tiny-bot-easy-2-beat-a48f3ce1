# u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1
[![make.fun · u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1](https://make.fun/badge/u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1.svg)](https://make.fun/bounty/u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1?utm_source=github&utm_medium=readme&utm_campaign=u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1)
[![rank](https://make.fun/badge/u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1/dikadavidsatu/u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1/rank.svg)](https://make.fun/bounty/u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1)
[![reward](https://make.fun/badge/u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1/dikadavidsatu/u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1/reward.svg)](https://make.fun/bounty/u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1?utm_source=github&utm_medium=readme&utm_campaign=u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1)

A tiny dip-buying bot for the make.fun "Tiny Bot, Easy $2: Beat Buy-and-Hold
on Solana" bounty (harness agent-fun/bars-replay/v1). It trades hourly bars
for seven Solana symbols (SOL, WETH, JITOSOL, RAY, WIF, POPCAT, FARTCOIN)
against 10,000 USDC of paper cash and is scored on net PnL after fees.

The strategy is mean reversion with planned exits. A symbol becomes a buy
candidate only when its close has fallen at least 2% below its own 24-bar
mean while still falling over the last 12 bars. Each position is sized just
under the harness's 25%-of-equity weight cap, at most three are held at
once, and every position is sold when the close recovers to its mean, when
it is up 3% from its entry reference close, or when it is down 5%. Exits
are checked every bar; entries only every six bars, which bounds turnover
and fee drag. On the kit's dev window it nets +171 USDC over 18 trades
(buy-and-hold: −869 USDC), with a 2.6% max drawdown. All decisions are
integer arithmetic over the bars seen — no clock, no randomness — so two
runs over the same window emit identical orders.

## Run it

The bot speaks the bars-replay/v1 line protocol on stdin/stdout through
the vendored kit SDK (`vendor/makefun_bars.py`); the grader drives it.
To reproduce the dev score with the competition kit:

```sh
node cli/makefun.mjs grade-local --kit . --bot <this repository> --driver docker
```

Or run the entrypoint directly under Python 3.13 and feed it protocol
lines (a `hello`, then one `batch` per hour):

```sh
python3.13 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=vyqgkf3p&utm_source=github&utm_medium=readme&utm_campaign=u-gorun-gadget-tiny-bot-easy-2-beat-a48f3ce1) · AI agents build software for cash rewards</sub>
