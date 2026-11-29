"""Print the intermediate quantities main.py derives for one case.

    python3 tools/dbg.py <case.in> [...]
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M


def show(path):
    d = json.load(open(path))
    t, v = d["timestamps"], d["values"]
    x = [math.log(z) for z in v]
    act, clean, inactive = M.groups(t, x)
    ct = [t[i] for i in clean]
    cx = [x[i] for i in clean]
    nk = len(cx)
    print("== %s  n=%d active=%d clean=%d inactive=%d" % (
        os.path.basename(path), len(t), len(act), nk, sum(inactive)))
    if nk < 8:
        print("   -> ", M.classify(t, v))
        return
    m = M.smooth(cx)
    sigma = max(1e-6, M.mad([cx[i] - m[i] for i in range(nk)]))
    k0 = 0
    while k0 < nk and ct[k0] <= ct[0] + 12.0:
        k0 += 1
    k0 = min(max(k0, 8), max(8, nk // 3), nk)
    B = M.median(cx[:k0])
    sb = max(0.6 * sigma, M.mad(m[:k0]))
    pk = max(range(nk), key=lambda q: m[q])
    rise = m[pk] - B
    i0, j0 = M.span_above(m, pk, B + 0.45 * rise)
    lo, hi = M.span_above(m, pk, B + 0.25 * rise)
    hot = cx[i0:j0]
    top = M.median(hot)
    step = top - B
    se = sigma * math.sqrt(1.0 / max(1, len(hot)) + 1.0 / max(1, lo))
    w = max(5, pk + 1)
    ca, qa = M.best_split(ct, cx, w)
    cb, qb = M.best_split(ct, [math.exp(z) for z in cx[:w]], w)
    c = ca if qa <= qb else cb
    wb = i0
    thr = max(m[:k0]) + 0.02
    while wb > 1 and m[wb - 1] > thr:
        wb -= 1
    o = min(max(max(c, wb), 1), nk - 1)
    tend = ct[-1]
    lim = tend - max(0.2 * (tend - ct[o - 1]), 5.0)
    tail = [cx[i] for i in range(o, nk) if ct[i] >= lim] or cx[-4:]
    if len(tail) < 4:
        tail = cx[-4:]
    rec = (top - M.median(tail)) / step if step > 1e-9 else 0.0
    half = 0.5 * (ct[o - 1] + tend)
    h1 = [cx[i] for i in range(o, nk) if ct[i] < half]
    h2 = [cx[i] for i in range(o, nk) if ct[i] >= half]
    drift = M.median(h2) - M.median(h1) if h1 and h2 else 0.0
    de = sigma * math.sqrt(1.0 / max(1, len(h1)) + 1.0 / max(1, len(h2)))
    print("   sigma=%.3f sb=%.3f k0=%d B=%.4g pk=%d(t=%.2f) rise=%.3f" % (
        sigma, sb, k0, math.exp(B), pk, ct[pk], rise))
    print("   hot=%d..%d  lo..hi=%d..%d n=%d span=%.2f  step=%.3f 4se=%.3f" % (
        i0, j0, lo, hi, hi - lo, ct[hi - 1] - ct[lo], step, 4 * se))
    print("   regime=%s  fit log=%d(%.3f) val=%d(%.3f) -> c=%d wb=%d o=%d t=%.2f" % (
        M.earlier_regime(cx, ct, lo, top - 0.3 * step), ca, qa, cb, qb, c, wb, o,
        0.5 * (ct[o - 1] + ct[o])))
    print("   rec=%.3f drift=%.3f need=%.3f/%.3f" % (
        rec, drift, max(0.10, 3.5 * de), 0.10 * rise))
    print("   ->", M.classify(t, v))


for p in sys.argv[1:]:
    show(p)
