"""Synthesise vibration cases with a known label and onset.

    python3 tools/gen.py <outdir> [count] [seed]

Writes <outdir>/input/g-<i>.in and <outdir>/reference/g-<i>.out, in the shape of
the public examples: uneven sampling with gaps, inactive periods that log a low
floor or nothing, restart transients, recurring operating levels, isolated
glitches, daily/weekly cycles, heavy-tailed noise and a dense burst of readings
closing the series.  Every case is checked against the brief's own counting
rules before it is kept, so the reference label is never ambiguous.
"""

import json
import math
import os
import random
import sys

LABELS = ("no_change", "sustained_rise", "step_stable", "spike_recovery",
          "insufficient_data")


def shape(kind, t, onset, p):
    """Multiplier on the baseline at time t."""
    u = t - (onset if onset is not None else 0.0)
    if kind == "flat":
        return 1.0
    if kind == "drift":
        return 1.0 + p["d"] * t / p["T"]
    if u <= 0.0:
        return 1.0
    if kind == "rise_lin":
        return 1.0 + p["k"] * u
    if kind == "rise_exp":
        return math.exp(p["k"] * u)
    if kind == "rise_slow":
        return 1.0 + p["k"] * math.sqrt(u)
    if kind == "rise_two":
        a = 1.0 + (p["s1"] - 1.0) * min(u, p["w1"]) / p["w1"]
        v = min(max(u - p["g"], 0.0), p["w2"])
        return a * (1.0 + (p["s2"] - 1.0) * v / p["w2"])
    if kind == "step":
        return p["s"]
    if kind == "step_ramp":
        return 1.0 + (p["s"] - 1.0) * min(u / p["w"], 1.0)
    if kind == "step_over":
        return p["s"] * (1.0 + p["o"] * math.exp(-u / p["tau"]))
    if kind == "spike":
        if u < p["up"]:
            return 1.0 + (p["s"] - 1.0) * u / p["up"]
        if u < p["up"] + p["w"]:
            return p["s"]
        d = u - p["up"] - p["w"]
        return p["r"] + (p["s"] - p["r"]) * math.exp(-d / p["tau"])
    raise ValueError(kind)


def times(rng, span, rate, ngap, burst=True):
    """Uneven timestamps over [0, span] with gaps and a dense closing burst."""
    out = [0.0]
    gaps = sorted(rng.uniform(0.15, 0.85) * span for _ in range(ngap))
    glen = [rng.uniform(3.0, 0.3 * span + 4.0) for _ in gaps]
    t = 0.0
    while t < span:
        t += rng.expovariate(rate) * rng.uniform(0.6, 1.6) + 0.02
        for g, L in zip(gaps, glen):
            if g < t < g + L:
                t = g + L
        if t < span:
            out.append(t)
    out.append(span)
    if burst:
        last = span
        for _ in range(rng.randint(5, 11)):
            last += rng.uniform(0.0005, 0.02)
            out.append(last)
    return sorted(set(out))


def build(rng, want):
    span = rng.choice([45.0, 60.0, 70.0, 90.0, 90.0, 90.0, 90.0, 120.0, 180.0])
    a0 = 10.0 ** rng.uniform(-2.0, 4.0)
    sig = rng.uniform(0.01, 0.13)     # the public examples measure 0.009 .. 0.102
    heavy = rng.random() < 0.4
    cyc = rng.uniform(0.0, 0.14)
    per = rng.choice([1.0, 7.0, 3.5])
    rate = rng.uniform(0.6, 2.5)

    kind, onset, p = "flat", None, {"T": span}
    if want == "no_change":
        if rng.random() < 0.5:
            kind, p = "drift", {"T": span, "d": rng.uniform(-0.09, 0.09)}
    elif want == "sustained_rise":
        kind = rng.choice(["rise_lin", "rise_exp", "rise_slow", "rise_two"])
    elif want == "step_stable":
        kind = rng.choice(["step", "step", "step_ramp", "step_over"])
    elif want == "spike_recovery":
        kind = "spike"

    if want in ("sustained_rise", "step_stable", "spike_recovery"):
        onset = rng.uniform(0.18, 0.55) * span
        rest = span - onset
        if kind == "rise_lin":
            p = {"k": rng.uniform(1.5, 9.0) / rest}
        elif kind == "rise_exp":
            p = {"k": math.log(rng.uniform(2.5, 12.0)) / rest}
        elif kind == "rise_slow":
            p = {"k": rng.uniform(1.5, 6.0) / math.sqrt(rest)}
        elif kind == "rise_two":
            p = {"s1": rng.uniform(1.5, 3.0), "w1": rest * rng.uniform(0.1, 0.25),
                 "s2": rng.uniform(1.5, 3.0), "g": rest * rng.uniform(0.4, 0.6),
                 "w2": rest * rng.uniform(0.05, 0.2)}
        elif kind == "step":
            p = {"s": rng.uniform(1.35, 5.0)}
        elif kind == "step_ramp":
            p = {"s": rng.uniform(1.35, 5.0), "w": rng.uniform(0.3, 3.0)}
        elif kind == "step_over":
            p = {"s": rng.uniform(1.35, 5.0), "o": rng.uniform(0.2, 0.6),
                 "tau": rng.uniform(0.5, 2.5)}
        else:
            p = {"s": rng.uniform(1.8, 4.5), "up": rng.uniform(0.0, 1.0),
                 "w": rng.uniform(2.5, 0.25 * rest + 3.0),
                 "r": rng.uniform(1.0, 1.12), "tau": rng.uniform(0.8, 3.0)}
            p["w"] = min(p["w"], max(2.5, rest - 16.0))

    sub = None
    if want == "insufficient_data":
        sub = rng.choice(["A", "A", "B", "B", "C", "C"])
        if sub == "A":
            rate = rng.uniform(0.04, 0.16)
        elif sub == "B":
            span = rng.uniform(4.0, 13.0)
            rate = rng.uniform(1.5, 6.0)
        else:
            kind = "step"
            p = {"s": rng.uniform(1.6, 4.0)}

    t = times(rng, span, rate, rng.randint(0, 3) if sub != "B" else 0,
              burst=sub != "C")
    if sub == "B":
        t = [z for z in t if z <= span]
    if sub == "C":
        # the departure sits in the last 2..5 readings, inside the 7-day window
        q = rng.randint(2, 5)
        if len(t) < q + 12:
            return None
        onset = 0.5 * (t[-q - 1] + t[-q])
        if t[-1] - onset >= 6.5:
            return None

    # inactive periods and their floor
    floor = a0 * 10.0 ** -rng.uniform(0.7, 2.2)
    inact = []
    if sub not in ("A", "B") and rng.random() < 0.65:
        for _ in range(rng.randint(1, 3)):
            a = rng.uniform(0.03, 0.9) * span
            inact.append((a, a + rng.uniform(2.0, 0.22 * span + 3.0)))
    logs_floor = rng.random() < 0.7
    transient = rng.random() < 0.55

    # recurring operating levels, in blocks
    lev = [1.0]
    if rng.random() < 0.35:
        lev = [1.0, rng.uniform(1.3, 2.2)]
    bw = rng.uniform(0.5, 4.0)

    if onset is not None:                 # the pair that brackets the onset
        t = sorted(set(t + [onset - 0.0625, onset + 0.0625]))

    ts, vs, active = [], [], []
    for z in t:
        if any(a <= z <= b for (a, b) in inact):
            if logs_floor:
                ts.append(z)
                vs.append(floor * math.exp(rng.gauss(0.0, 0.25)))
                active.append(False)
            continue
        g = a0 * shape(kind, z, onset, p)
        g *= lev[int(z / bw) % len(lev)]
        g *= 1.0 + cyc * math.sin(2.0 * math.pi * z / per)
        if transient:
            for (a, b) in inact:
                if 0.0 <= z - b < 2.5:
                    g *= 1.0 + rng.uniform(0.8, 2.2) * math.exp(-(z - b) / 0.8)
        e = rng.gauss(0.0, sig)
        if heavy and rng.random() < 0.04:
            e += rng.gauss(0.0, 3.0 * sig)
        ts.append(z)
        vs.append(min(1e6, max(1e-9, g * math.exp(e))))
        active.append(True)

    # isolated sensor glitches, inside active stretches only
    spots = [i for i in range(1, len(ts) - 1)
             if active[i] and active[i - 1] and active[i + 1]]
    rng.shuffle(spots)
    for i in spots[:rng.randint(0, 3)]:
        vs[i] *= rng.choice([0.01, 0.02, 4.0, 7.0])

    return ts, vs, active, onset, sub, kind


def ok(ts, vs, active, want, onset, sub):
    """Check the brief's own counting rules, so the reference is unambiguous."""
    at = [ts[i] for i in range(len(ts)) if active[i]]
    if len(at) < 4 or len(ts) < 4 or len(ts) > 30000:
        return False
    if max(vs) > 1e6 or min(vs) <= 0.0:
        return False
    enough = len(at) >= 15 and at[-1] - at[0] >= 14.0
    if want == "insufficient_data":
        if sub == "A":
            return len(at) < 15 and len(at) >= 5
        if sub == "B":
            return len(at) >= 15 and at[-1] - at[0] < 14.0
        if not enough:
            return False
        tail = [a for a in at if a >= onset]
        pre = [a for a in at if a < onset]
        if not (2 <= len(tail) <= 5) or len(pre) < 9:
            return False
        if pre[-1] - pre[0] < 10.0:
            return False
        return at[-1] - 0.5 * (pre[-1] + tail[0]) < 7.0
    if not enough:
        return False
    if want == "no_change":
        return True
    pre = [a for a in at if a < onset]
    post = [a for a in at if a >= onset]
    if len(pre) < 8 or len(post) < 9:
        return False
    if pre[-1] - pre[0] < 12.0 or post[-1] - post[0] < 16.0:
        return False
    if want == "spike_recovery":                  # elevation and recovery both
        hi = [v for a, v in zip(at, vs) if onset <= a <= onset + 2.0]
        return len(hi) >= 3
    return True


def generate(n, seed):
    rng = random.Random(seed)
    out = []
    tries = 0
    while len(out) < n and tries < 400 * n:
        tries += 1
        want = LABELS[len(out) % len(LABELS)]
        made = build(rng, want)
        if made is None:
            continue
        ts, vs, active, onset, sub, kind = made
        if not ok(ts, vs, active, want, onset, sub):
            continue
        out.append(({"timestamps": ts, "values": vs},
                    {"label": want,
                     "onset_time": onset if want in LABELS[1:4] else None},
                    (sub or kind)))
    return out


def main():
    dst = sys.argv[1] if len(sys.argv) > 1 else "tmp/synth"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 7
    inp = os.path.join(dst, "input")
    ref = os.path.join(dst, "reference")
    os.makedirs(inp, exist_ok=True)
    os.makedirs(ref, exist_ok=True)
    for f in os.listdir(inp):
        os.remove(os.path.join(inp, f))
    for f in os.listdir(ref):
        os.remove(os.path.join(ref, f))
    cases = generate(n, seed)
    for i, (din, dref, tag) in enumerate(cases):
        cid = "g-%04d-%s-%s" % (i, dref["label"][:4], tag)
        with open(os.path.join(inp, cid + ".in"), "w") as fh:
            fh.write(json.dumps(din) + "\n")
        with open(os.path.join(ref, cid + ".out"), "w") as fh:
            fh.write(json.dumps(dref) + "\n")
    print("wrote %d cases to %s" % (len(cases), dst))


if __name__ == "__main__":
    main()
