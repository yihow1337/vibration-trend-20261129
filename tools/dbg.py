"""Print the working out main.py recorded for one case.

    python3 tools/dbg.py <case.in> [...]

Reads main.TRACE, so it always shows what the program actually computed.
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M


def g(k, default=None):
    return M.TRACE.get(k, default)


def show(path):
    d = json.load(open(path))
    t, v = d["timestamps"], d["values"]
    M.TRACE.clear()
    out = M.classify(t, v)
    nk = g("nk", 0)
    print("== %s  n=%d active=%d clean=%d inactive=%d" % (
        os.path.basename(path), len(t), len(g("at", [])), nk,
        sum(g("inactive", []))))
    if "step" not in M.TRACE:
        print("   -> %r  (returned before the shape analysis)" % (out,))
        return
    ct = g("ct")
    print("   sigma=%.3f k0=%d B=%.4g pk=%d(t=%.2f) rise=%.3f" % (
        g("sigma"), g("k0"), math.exp(g("B")), g("pk"), ct[g("pk")], g("rise")))
    print("   hot=%d..%d lo..hi=%d..%d n=%d span=%.2f need=%.1f step=%.3f 4se=%.3f" % (
        g("i0"), g("j0"), g("lo"), g("hi"), g("hi") - g("lo"),
        ct[g("hi") - 1] - ct[g("lo")], g("need"), g("step"), 4 * g("se")))
    print("   genuine=%s  c=%d wb=%d o=%d onset=%.2f" % (
        g("genuine"), g("c"), g("wb"), g("o"), 0.5 * (ct[g("o") - 1] + ct[g("o")])))
    if "rec" in M.TRACE:
        print("   rec=%.3f (spike>=0.40)  drift=%.3f need=%.3f/%.3f  label=%s" % (
            g("rec"), g("drift"), max(0.10, 3.5 * g("de")), 0.10 * g("rise"),
            g("label")))
    print("   ->", out)


for p in sys.argv[1:]:
    show(p)
