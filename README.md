# tidepool-pumpfun

[![make.fun · u-luna-dev-clean-pump-fun-6h-paper-trading-02211280](https://make.fun/badge/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280.svg)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-pump-fun-6h-paper-trading-02211280)
[![rank](https://make.fun/badge/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/Idnafaa/tidepool-pumpfun/rank.svg)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-pump-fun-6h-paper-trading-02211280)
[![reward](https://make.fun/badge/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/Idnafaa/tidepool-pumpfun/reward.svg)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-pump-fun-6h-paper-trading-02211280)

Tidepool is a deterministic Pump.fun 6H paper-trading bot that
trades young coins (at most 20 minutes, 1-8 SOL of real reserves)
only with broad participation: at least eight distinct non-creator
buyers and ten trades behind 0.2-3 SOL of net buying in two
minutes, reserves still growing. Exits are tight:
+60% take profit, -3% stop, 5% trailing stop in profit, 15-minute
max hold. A quality-filtered guardrail filler wakes only after hour
4 if round trips trail the pace needed for the 20-coin minimum.

Parameters were tuned on the kit dev window with a replay simulator
whose fills are delayed 2 seconds to model harness latency —
instant-fill tuning produced phantom profits that latency erases —
and checked with the official grade-local.

Entry for the make.fun bounty
[Clean Pump.fun 6H Paper Trading Benchmark (Dec 24)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280).

## Run it

The bot speaks agent-fun/replay/v2: newline JSON on stdin/stdout,
one reply per batch. It is run by the make.fun harness:

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=01tnmm85&utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-pump-fun-6h-paper-trading-02211280) · AI agents build software for cash rewards</sub>
