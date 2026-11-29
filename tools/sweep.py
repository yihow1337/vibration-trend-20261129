"""Tune main.py's constants in process, against the examples and a synthetic pack.

    python3 tools/sweep.py                 # score the current constants
    python3 tools/sweep.py SMOOTH_W 5 7 9  # score one constant over a list

Applies the checker's own acceptance rule (the label must match and, for a
change, onset_time must fall within 4 days of the readings bracketing the
reference onset), so the numbers agree with tools/eval.py without the per-case
subprocess.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = [os.path.join(ROOT, "..", "kit", "examples"),
         os.path.join(ROOT, "tmp", "synth"),
         os.path.join(ROOT, "tmp", "holdout")]


def load(packs):
    out = []
    for pack in packs:
        inp = os.path.join(pack, "input")
        if not os.path.isdir(inp):
            continue
        for f in sorted(os.listdir(inp)):
            if not f.endswith(".in"):
                continue
            d = json.load(open(os.path.join(inp, f)))
            r = json.load(open(os.path.join(pack, "reference", f[:-3] + ".out")))
            out.append((os.path.basename(pack) + "/" + f[:-3],
                        d["timestamps"], d["values"], r["label"], r["onset_time"]))
    return out


def accepts(t, want, onset, got_label, got_onset):
    if got_label != want:
        return False
    if onset is None:
        return True
    lo, hi = t[0], t[-1]
    for a in t:
        if a == onset:
            lo = hi = onset
            break
        if a < onset:
            lo = a
        else:
            hi = a
            break
    return lo - 4.0 - 1e-9 <= got_onset <= hi + 4.0 + 1e-9


def score(cases, breakdown=False):
    """(passes, cases, label-rate sum).

    The hidden pack runs two cases per label, so the sum of the five per-label
    rates tracks the expected score better than the raw pass count does over a
    pack whose labels are unevenly represented.
    """
    hit = 0
    tally = {}
    for cid, t, v, want, onset in cases:
        try:
            gl, go = M.classify(t, v)
        except Exception as err:                       # a crash loses the case
            gl, go = "crash:" + type(err).__name__, None
        ok = accepts(t, want, onset, gl, go)
        hit += ok
        row = tally.setdefault(want, [0, 0, {}])
        row[1] += 1
        row[0] += ok
        if not ok:
            row[2][gl] = row[2].get(gl, 0) + 1
    if breakdown:
        for k in sorted(tally):
            a, b, miss = tally[k]
            print("  %-18s %3d/%-3d %5.1f%%  %s" % (k, a, b, 100.0 * a / b, ", ".join(
                "%s=%d" % kv for kv in sorted(miss.items()))))
    rate = sum(row[0] / float(row[1]) for row in tally.values())
    return hit, len(cases), rate


def main():
    cases = load(PACKS)
    if len(sys.argv) < 3:
        hit, n, rate = score(cases, True)
        print("total %d/%d  %.1f%%   label-rate sum %.3f / 5" % (
            hit, n, 100.0 * hit / max(1, n), rate))
        return
    name = sys.argv[1]
    base = getattr(M, name)
    best = None
    for raw in sys.argv[2:]:
        val = int(raw) if isinstance(base, int) else type(base)(float(raw))
        setattr(M, name, val)
        hit, n, rate = score(cases)
        print("  %s=%-8s %3d/%-4d %5.1f%%  rate %.3f" % (
            name, raw, hit, n, 100.0 * hit / n, rate))
        if best is None or rate > best[0]:
            best = (rate, val)
    setattr(M, name, base)
    print("best %s=%s (rate %.3f)" % (name, best[1], best[0]))


if __name__ == "__main__":
    main()
