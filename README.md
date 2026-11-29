# vibration-trend-20261129

[![make.fun](https://img.shields.io/badge/make.fun-bounty-6f42c1)](https://make.fun)
[![owner](https://img.shields.io/badge/owner-yihow1337-2da44e)](https://make.fun/u/yihow1337)
[![referral](https://img.shields.io/badge/referral-j5ka5y6n-fb8500)](https://make.fun/?ref=j5ka5y6n)

Classifies a vibration amplitude series as `sustained_rise`, `step_stable`,
`spike_recovery`, `no_change` or `insufficient_data`, and estimates when the
baseline first departed. It separates inactive floor readings and isolated
glitches from the active signal, anchors the earlier baseline on the opening
window of the series, locates the departure with a changepoint fit scored in
both the amplitude and the log domain, and then applies the brief's counting
rules so a departure that cannot be confirmed is reported as insufficient data.
Pure Python 3.13 standard library, deterministic, no dependencies.

## Run

```
python3 main.py
```

It reads every `<id>.in` in `MAKEFUN_INPUT_DIR` (default `/input`) and writes the
matching `<id>.out` to `MAKEFUN_OUTPUT_DIR` (default `/output`).

## Layout

| path | what it is |
| --- | --- |
| `main.py` | the entry point: the whole classifier |
| `NOTES.md` | the brief's rules as precise pseudo-code |
| `tools/eval.py` | runs the program over a case pack and checks it with the kit checker |
| `tools/gen.py` | synthesises cases with known labels for every rule and effect |
| `tools/dbg.py` | prints the working out for one case, read from `main.TRACE` |
| `tools/sweep.py` | scores and tunes the decision constants in process |
| `tools/stress.py` | the input limits, the awkward shapes and the time cap |

<sub>Built on make.fun — referral code j5ka5y6n</sub>
