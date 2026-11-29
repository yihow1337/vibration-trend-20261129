"""Vibration trend classification and onset estimation.

Reads one JSON line {"timestamps": [...], "values": [...]} from every *.in file in
MAKEFUN_INPUT_DIR and writes {"label": ..., "onset_time": ...} to the matching
*.out file in MAKEFUN_OUTPUT_DIR.  See NOTES.md for the rules this implements.
"""

import json
import math
import os

CHANGE = ("sustained_rise", "step_stable", "spike_recovery")
NONE = ("no_change", "insufficient_data")

MIN_ACTIVE = 15          # rule A
MIN_SPAN = 14.0          # rule B / confirmation
MIN_PRE, PRE_SPAN = 6, 10.0
MIN_POST, POST_SPAN = 7, 14.0
TAIL_WINDOW = 7.0        # rule C

FLOOR_GAP = math.log(1.45)   # smallest log gap that may separate a floor
FLOOR_SHARE = 0.62           # a floor never holds more than this share
TRIM_RATIO = math.log(6.0)   # leading/trailing inactive run
GLITCH_RATIO = math.log(2.5)
DELTA_MIN = math.log(1.17)   # smallest departure that is not negligible drift
SMOOTH_W = 9                 # readings in the centred window the baseline uses
REGIME_N = 5                 # readings a recurring operating level must hold
REGIME_DAYS = 3.0            # ... and days
REGIME_FRAC = 0.30           # how far below the departure's level still counts
SPIKE_REC = 0.40             # share of the departure a spike must give back
DRIFT_ABS = 0.10             # late drift that still means the rise goes on
DRIFT_REL = 0.10             # ... as a share of the whole departure
DRIFT_SE = 3.5               # ... in standard errors
BAND_MARGIN = 0.02           # slack above the old baseline's own highest point
TAILC_SIGMA = 2.5            # reading noises a rule C tail must clear
TAILC_SPAN = 0.25            # days a rule C tail must cover to be a departure

TRACE = {}                   # tools/dbg.py reads the last case's working out here


def median(a):
    s = sorted(a)
    n = len(s)
    if not n:
        return 0.0
    h = n // 2
    return s[h] if n % 2 else 0.5 * (s[h - 1] + s[h])


def mad(a):
    if not a:
        return 0.0
    m = median(a)
    return 1.4826 * median([abs(z - m) for z in a])


def floor_mask(x):
    """Mark readings sitting on a low inactive floor (or a recurring low level).

    The split is the widest relative gap in the sorted log values whose low group
    is interleaved in time: at least 3 active readings lie before the last low
    reading and at least 3 lie after the first one.  That holds for an inactive
    period in the middle and for a recurring low operating level, but not for the
    quiet half of a plain step, whose low group is a solid prefix.  A purely
    leading or trailing low run is trimmed afterwards, against the active median.
    """
    n = len(x)
    order = sorted(range(n), key=lambda i: x[i])
    sx = [x[i] for i in order]
    best_gap, best_k = 0.0, 0
    lo_i, hi_i = n, -1
    top = int(FLOOR_SHARE * n)
    for k in range(1, top + 1):
        j = order[k - 1]
        if j < lo_i:
            lo_i = j
        if j > hi_i:
            hi_i = j
        gap = sx[k] - sx[k - 1]
        if gap < FLOOR_GAP or gap <= best_gap:
            continue
        if hi_i - (k - 1) < 3 or (n - 1 - lo_i) - (k - 1) < 3:
            continue
        best_gap, best_k = gap, k
    mask = [False] * n
    for i in order[:best_k]:
        mask[i] = True
    act = [x[i] for i in range(n) if not mask[i]]
    if act:
        cut = median(act) - TRIM_RATIO
        limit = int(0.4 * n)
        used = 0
        for step in (range(n), range(n - 1, -1, -1)):
            for i in step:
                if mask[i]:
                    continue
                if x[i] < cut and used < limit:
                    mask[i] = True
                    used += 1
                else:
                    break
    return mask


def groups(t, x):
    """(active indices, clean indices, inactive flags).

    active = every reading outside an inactive period, glitches included, as
    rules A and B count them.  clean = active minus glitches, used for values.
    """
    n = len(t)
    low = floor_mask(x)
    inactive = [False] * n
    glitch = [False] * n
    i = 0
    while i < n:
        if not low[i]:
            i += 1
            continue
        j = i
        while j < n and low[j]:
            j += 1
        if j - i >= 2 or i == 0 or j == n:
            for k in range(i, j):
                inactive[k] = True
        else:
            glitch[i] = True
        i = j
    act = [i for i in range(n) if not inactive[i]]
    mid = [i for i in act if not glitch[i]]
    k = len(mid)
    for p in range(k):
        i = mid[p]
        a = [x[mid[q]] for q in range(max(0, p - 3), p)]
        b = [x[mid[q]] for q in range(p + 1, min(k, p + 4))]
        if not a or not b:
            continue
        ma, mb = median(a), median(b)
        if x[i] - max(ma, mb) > GLITCH_RATIO or min(ma, mb) - x[i] > GLITCH_RATIO:
            glitch[i] = True
    clean = [i for i in mid if not glitch[i]]
    return act, clean, inactive


def smooth(x):
    """A robust local baseline: the median of the readings around each one.

    A median over a centred window of readings, not of days: sampling density
    varies by orders of magnitude inside one series, and a window fixed in days
    would flatten a short departure out of a sparse stretch.
    """
    n = len(x)
    r = max(1, min(SMOOTH_W // 2, (n - 1) // 2))
    return [median(x[max(0, i - r):i + r + 1]) for i in range(n)]


def span_above(m, pk, thr):
    """The maximal run of m > thr that holds the peak."""
    i = pk
    while i > 0 and m[i - 1] > thr:
        i -= 1
    j = pk + 1
    while j < len(m) and m[j] > thr:
        j += 1
    return i, j


def earlier_regime(x, t, upto, cut):
    """True when a sustained earlier stretch already sat at or above `cut`.

    That is the brief's return to an earlier high regime, and the recurring
    operating level that would otherwise mimic a change.  A short burst is not
    one, nor is a run of heavy-tailed noise: the stretch has to hold the level
    over REGIME_N readings and REGIME_DAYS days.
    """
    k = REGIME_N - 1
    for p in range(0, upto - k):
        if t[p + k] - t[p] >= REGIME_DAYS and median(x[p:p + REGIME_N]) >= cut:
            return True
    return False


def best_split(t, x, hi):
    """Changepoint in [2, hi), least squares over two rival shapes.

    Step: one level before the break and another after it -- the abrupt step and
    the plateau of a step across an inactive period.
    Ramp: one level before and a straight rise out of that same level after it,
    continuous at the break -- a sustained rise, a finite ramp, a spike's climb.
    Both are scanned together and the smaller residual sum of squares wins, so
    the break lands where the baseline actually leaves the old level.  The cost
    comes back as a share of the total spread, which is comparable across the two
    domains the caller fits in: a rise that is straight in amplitude is bent in
    the log, and the other way about, so whichever domain the departure is
    straight in explains more of the spread and names the break.
    """
    n = hi
    if n < 5:
        return max(2, n - 2), 1.0
    sx = [0.0] * (n + 1)
    sxx = [0.0] * (n + 1)
    st = [0.0] * (n + 1)
    stt = [0.0] * (n + 1)
    stx = [0.0] * (n + 1)
    for i in range(n):
        a, b = t[i], x[i]
        sx[i + 1] = sx[i] + b
        sxx[i + 1] = sxx[i] + b * b
        st[i + 1] = st[i] + a
        stt[i + 1] = stt[i] + a * a
        stx[i + 1] = stx[i] + a * b
    tx = sx[n]
    ctt = sxx[n] - tx * tx / n
    best_c, best_cost = 2, float("inf")
    for c in range(2, n - 1):
        k = n - c
        dx = tx - sx[c]
        if dx / k > sx[c] / c:                       # only an upward departure
            pre = sxx[c] - sx[c] * sx[c] / c
            cost = pre + (sxx[n] - sxx[c] - dx * dx / k)
            if cost < best_cost:
                best_c, best_cost = c, cost
        tau = 0.5 * (t[c - 1] + t[c])
        dt = st[n] - st[c]
        su = dt - k * tau
        suu = (stt[n] - stt[c]) - 2.0 * tau * dt + k * tau * tau
        sux = (stx[n] - stx[c]) - tau * dx
        cuu = suu - su * su / n
        cux = sux - su * tx / n
        if cuu > 1e-12 and cux > 0.0:
            cost = ctt - cux * cux / cuu
            if cost < best_cost:
                best_c, best_cost = c, cost
    return best_c, best_cost / ctt if ctt > 1e-12 else 1.0


def confirmed(at, onset):
    pre = [a for a in at if a < onset]
    post = [a for a in at if a >= onset]
    if len(pre) < MIN_PRE or len(post) < MIN_POST:
        return False
    if pre[-1] - pre[0] < PRE_SPAN or post[-1] - post[0] < POST_SPAN:
        return False
    return True


def restarted(t, inactive, k):
    """True when an inactive period ended within two days before reading k."""
    j = k - 1
    while j >= 0 and t[k] - t[j] <= 2.0:
        if inactive[j]:
            return True
        j -= 1
    return False


def tail_rule_c(at, tall, ct, cx, m, inactive, clean, sigma):
    """Rule C: a clear upward departure only at the very end.

    2..5 elevated readings close the series, the readings before them sit on the
    old baseline, and the last active timestamp is less than 7 days past the
    midpoint between the last pre-departure and the first elevated timestamp.
    Both times come from the full active timestamps, glitches included.
    """
    nk = len(cx)
    for q in range(2, 6):
        s = nk - q
        if s < MIN_PRE:
            break
        B = median(cx[:s])
        top = median(cx[s:])
        delta = max(DELTA_MIN, 1.5 * (max(m[:s]) - B), TAILC_SIGMA * sigma)
        if cx[s - 1] > B + delta or not all(z > B + delta for z in cx[s:]):
            continue
        if ct[-1] - ct[s] < TAILC_SPAN:
            return False       # one burst of readings, not a departure in time
        if restarted(tall, inactive, clean[s]):
            return False                       # a restart transient
        if earlier_regime(cx, ct, s, top - REGIME_FRAC * (top - B)):
            return False                       # a return to an earlier regime
        before = [a for a in at if a < ct[s]]
        if not before:
            return False
        return at[-1] - 0.5 * (before[-1] + ct[s]) < TAIL_WINDOW
    return False


def classify(t, v):
    n = len(t)
    x = [math.log(z) if z > 0 else -40.0 for z in v]
    act, clean, inactive = groups(t, x)
    at = [t[i] for i in act]
    if len(act) < MIN_ACTIVE or at[-1] - at[0] < MIN_SPAN:
        return "insufficient_data", None
    if len(clean) < 8:
        return "insufficient_data", None

    ct = [t[i] for i in clean]
    cx = [x[i] for i in clean]
    nk = len(cx)
    m = smooth(cx)                                  # the baseline over time
    sigma = max(1e-6, mad([cx[i] - m[i] for i in range(nk)]))   # reading noise

    # The earlier baseline.  A confirmed change has at least 6 active readings over
    # at least 10 days strictly before its onset, so the opening window of the
    # series is always pre-change and anchors the baseline without any fitting.
    k0 = 0
    while k0 < nk and ct[k0] <= ct[0] + 12.0:
        k0 += 1
    k0 = min(max(k0, 8), max(8, nk // 3), nk)
    B = median(cx[:k0])

    # the departure's peak, and the fitted break in whichever domain it is the
    # straighter in; neither depends on the baseline level
    pk = max(range(nk), key=lambda q: m[q])
    w = max(5, pk + 1)
    ca, qa = best_split(ct, cx, w)
    cb, qb = best_split(ct, [math.exp(z) for z in cx[:w]], w)
    c = min(max(ca if qa <= qb else cb, 2), nk - 1)

    # Two passes: the opening window anchors the baseline, the departure it finds
    # then gives the whole pre-onset region to re-estimate the baseline and its
    # band over.  An early restart transient biases a short window, a long one
    # cannot be trusted until the onset is known.
    o = k0
    for _ in range(2):
        rise = m[pk] - B
        i0, j0 = span_above(m, pk, B + 0.45 * rise)
        lo, hi = span_above(m, pk, B + 0.25 * rise)
        thr = max(m[:max(k0, min(o, i0))]) + BAND_MARGIN
        wb = i0
        while wb > 1 and m[wb - 1] > thr:
            wb -= 1
        o = min(max(max(c, wb), 1), nk - 1)
        B = min(B, median(cx[:max(8, o)]))
    wb = min(max(wb, 1), nk - 1)

    hot = cx[i0:j0]
    top = median(hot)
    step = top - B
    se = sigma * math.sqrt(1.0 / max(1, len(hot)) + 1.0 / max(1, lo))
    need = 5.0 if restarted(t, inactive, clean[lo]) else 2.5
    genuine = (step > max(DELTA_MIN, 4.0 * se)
               and hi - lo >= 4 and ct[hi - 1] - ct[lo] >= need
               and not earlier_regime(cx, ct, lo, top - REGIME_FRAC * step))
    TRACE.update(locals())
    if not genuine:
        if tail_rule_c(at, t, ct, cx, m, inactive, clean, sigma):
            return "insufficient_data", None
        return "no_change", None

    # The break where the level rises most steeply, a third reading of the onset
    # beside the fit and the walk-back.  The three fail in different directions --
    # the fit extrapolates and can run early, the walk-back waits for the
    # departure to clear the old band and runs late -- so their median is steadier
    # than any one of them.
    jp, best = 1, -1e300
    for p in range(3, min(nk - 3, i0 + 6)):
        d = median(cx[p:p + 5]) - median(cx[max(0, p - 5):p])
        if d > best:
            jp, best = p, d
    cc = min(max(c, 1), nk - 1)
    onset = sorted([0.5 * (ct[cc - 1] + ct[cc]), 0.5 * (ct[wb - 1] + ct[wb]),
                    0.5 * (ct[jp - 1] + ct[jp])])[1]

    tend = ct[-1]
    lim = tend - max(0.2 * (tend - ct[o - 1]), 5.0)
    tail = [cx[i] for i in range(o, nk) if ct[i] >= lim]
    if len(tail) < 4:
        tail = cx[-4:]
    E = median(tail)
    rec = (top - E) / step if step > 1e-9 else 0.0

    half = 0.5 * (ct[o - 1] + tend)
    h1 = [cx[i] for i in range(o, nk) if ct[i] < half]
    h2 = [cx[i] for i in range(o, nk) if ct[i] >= half]
    if h1 and h2:
        drift = median(h2) - median(h1)
        de = sigma * math.sqrt(1.0 / len(h1) + 1.0 / len(h2))
    else:
        drift, de = 0.0, 1.0

    if rec >= SPIKE_REC:
        label = "spike_recovery"
    elif drift > max(DRIFT_ABS, DRIFT_SE * de) and drift > DRIFT_REL * rise:
        label = "sustained_rise"
    else:
        label = "step_stable"

    TRACE.update(locals())
    if not confirmed(at, onset):
        return "insufficient_data", None
    return label, min(max(onset, t[0]), t[-1])


def answer(data):
    """One case's answer, falling back to a valid one rather than crashing.

    A crash loses the case outright, so anything unforeseen still leaves a
    parseable object behind: no_change is the answer that needs no onset.
    """
    try:
        label, onset = classify(data["timestamps"], data["values"])
    except Exception:
        label, onset = "no_change", None
    if label in CHANGE:
        t = data["timestamps"]
        if not isinstance(onset, float) or onset != onset or onset in (
                float("inf"), float("-inf")):
            label, onset = "no_change", None
        else:
            onset = min(max(float(onset), t[0]), t[-1])
    else:
        onset = None
    return json.dumps({"label": label, "onset_time": onset},
                      ensure_ascii=False, allow_nan=False)


def main():
    src = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    dst = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    try:
        os.makedirs(dst, exist_ok=True)
    except OSError:
        pass
    for name in sorted(os.listdir(src)):
        if not name.endswith(".in"):
            continue
        with open(os.path.join(src, name), "rb") as fh:
            data = json.loads(fh.read().decode("utf-8-sig"))
        with open(os.path.join(dst, name[:-3] + ".out"), "wb") as fh:
            fh.write((answer(data) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
