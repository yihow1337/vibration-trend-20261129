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
         os.path.join(ROOT, "tmp", "synth")]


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
            print("  %-18s %3d/%-3d  %s" % (k, a, b, ", ".join(
                "%s=%d" % kv for kv in sorted(miss.items()))))
    return hit, len(cases)


def main():
    cases = load(PACKS)
    if len(sys.argv) < 3:
        hit, n = score(cases, True)
        print("total %d/%d  %.1f%%" % (hit, n, 100.0 * hit / max(1, n)))
        return
    name = sys.argv[1]
    base = getattr(M, name)
    best = None
    for raw in sys.argv[2:]:
        val = type(base)(float(raw)) if not isinstance(base, int) else int(raw)
        setattr(M, name, val)
        hit, n = score(cases)
        print("  %s=%-8s %3d/%-4d %.1f%%" % (name, raw, hit, n, 100.0 * hit / n))
        if best is None or hit > best[0]:
            best = (hit, val)
    setattr(M, name, base)
    print("best %s=%s (%d)" % (name, best[1], best[0]))


if __name__ == "__main__":
    main()
