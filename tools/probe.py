"""Sweep onset estimators over every change case of a pack.

    python3 tools/probe.py [pack ...]

Reproduces main.py's preprocessing, then scores a set of candidate onset
estimators against the checker's own window (the bracketing readings, +-4 days).
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = [os.path.join(ROOT, "..", "kit", "examples"), os.path.join(ROOT, "tmp", "synth")]


def window(t, want):
    lo, hi = t[0], t[-1]
    for a in t:
        if a == want:
            return want - 4.0, want + 4.0
        if a < want:
            lo = a
        else:
            hi = a
            break
    return lo - 4.0, hi + 4.0


def walkback(m, start, thr):
    p = start
    while p > 1 and m[p - 1] > thr:
        p -= 1
    return p


def estimates(t, v):
    x = [math.log(z) for z in v]
    act, clean, inactive = M.groups(t, x)
    ct = [t[i] for i in clean]
    cx = [x[i] for i in clean]
    nk = len(cx)
    if nk < 8:
        return None, None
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
    step = M.median(cx[i0:j0]) - B
    w = max(5, pk + 1)
    ca, qa = M.best_split(ct, cx, w)
    cb, qb = M.best_split(ct, [math.exp(z) for z in cx[:w]], w)
    fit = min(max(ca if qa <= qb else cb, 2), nk - 1)
    fitlog = min(max(ca, 2), nk - 1)
    fitval = min(max(cb, 2), nk - 1)
    fitsm = min(max(M.best_split(ct, m, w)[0], 2), nk - 1)
    fitlo = min(max(M.best_split(ct, cx, max(5, i0 + 1))[0], 2), nk - 1)
    wb_sb = walkback(m, i0, B + max(0.6 * M.DELTA_MIN, 2.5 * sb))
    wb_sb4 = walkback(m, i0, B + max(0.6 * M.DELTA_MIN, 4.0 * sb))
    wb_q = walkback(m, i0, max(m[:k0]) + 0.02)
    wb_st = walkback(m, i0, B + 0.25 * step)
    wb_st2 = walkback(m, i0, B + 0.12 * step)
    top0 = max(m[:k0])
    wb_q0 = walkback(m, i0, top0)
    wb_q5 = walkback(m, i0, top0 + 0.05)
    wb_qh = walkback(m, i0, max(top0, B + 0.5 * sb) + 0.02)
    wb_qp = walkback(m, pk, top0 + 0.02)
    wb_qm = walkback(m, i0, min(top0 + 0.02, B + 0.5 * step))
    med3 = sorted([fit, wb_q, wb_st])[1]
    cand = {
        "mid_fit_wbq": (fit + wb_q) // 2,
        "max_fitlog_wbq": max(fitlog, wb_q), "max_fitval_wbq": max(fitval, wb_q),
        "wb_q0": wb_q0, "wb_q5": wb_q5, "wb_qh": wb_qh, "wb_qp": wb_qp,
        "wb_qm": wb_qm, "med3": med3,
        "max_fit_wbq0": max(fit, wb_q0), "max_fit_wbq5": max(fit, wb_q5),
        "max_fit_wbqm": max(fit, wb_qm), "max_fit_wbqp": max(fit, wb_qp),
    }
    cand.update({
        "fit": fit, "fitsm": fitsm, "fitlo": fitlo,
        "fitlog": fitlog, "fitval": fitval,
        "wb_sb": wb_sb, "wb_sb4": wb_sb4, "wb_q": wb_q, "wb_st": wb_st,
        "wb_st2": wb_st2, "lo": lo,
        "max_fit_wbsb": max(fit, wb_sb), "min_fit_wbsb": min(fit, wb_sb),
        "max_fit_wbq": max(fit, wb_q), "min_fit_wbq": min(fit, wb_q),
        "max_fit_wbst": max(fit, wb_st), "min_fit_wbst": min(fit, wb_st),
        "mid_fit_wbsb": (fit + wb_sb) // 2, "mid_fit_wbst": (fit + wb_st) // 2,
        "mid_fit_wbst2": (fit + wb_st2) // 2,
        "mid_fit_lo": (fit + lo) // 2,
        "mid_fitlog_wbst": (fitlog + wb_st) // 2,
        "max_fitlo_wbst": max(fitlo, wb_st),
    })
    out = {}
    for k, p in cand.items():
        p = min(max(p, 1), nk - 1)
        out[k] = 0.5 * (ct[p - 1] + ct[p])
    return out, None


def main():
    packs = sys.argv[1:] or PACKS
    score, total = {}, 0
    for pack in packs:
        inp = os.path.join(pack, "input")
        for f in sorted(os.listdir(inp)):
            if not f.endswith(".in"):
                continue
            ref = json.load(open(os.path.join(pack, "reference", f[:-3] + ".out")))
            if ref["onset_time"] is None:
                continue
            d = json.load(open(os.path.join(inp, f)))
            got, _ = estimates(d["timestamps"], d["values"])
            if got is None:
                continue
            total += 1
            a, b = window(d["timestamps"], ref["onset_time"])
            for k, o in got.items():
                score[k] = score.get(k, 0) + (1 if a <= o <= b else 0)
    for k in sorted(score, key=lambda z: -score[z]):
        print("  %-16s %3d/%-3d  %.1f%%" % (k, score[k], total,
                                            100.0 * score[k] / max(1, total)))


if __name__ == "__main__":
    main()
