"""Edge cases and the time cap.

    python3 tools/stress.py

Builds the awkward inputs the brief allows -- the shortest series, 30000
readings, every value equal, values at both ends of the allowed range, times at
the end of the allowed range, ties in the smoothing window -- runs classify on
each and reports the worst time against the 1.2 s cap.
"""

import json
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main as M

CAP = 1.2


def case(name, t, v):
    t0 = time.perf_counter()
    try:
        out = M.classify(t, v)
    except Exception as err:
        print("CRASH %-28s %s: %s" % (name, type(err).__name__, err))
        return
    ms = (time.perf_counter() - t0) * 1000.0
    text = json.dumps({"label": out[0], "onset_time": out[1]}, allow_nan=False)
    flag = "  <-- OVER CAP" if ms > CAP * 1000.0 else ""
    bad = ""
    if out[0] in ("sustained_rise", "step_stable", "spike_recovery"):
        if out[1] is None or not (t[0] <= out[1] <= t[-1]):
            bad = "  <-- onset outside the input range"
    elif out[1] is not None:
        bad = "  <-- onset should be null"
    print("%-28s %8.1fms  %s%s%s" % (name, ms, text, flag, bad))


def main():
    rng = random.Random(1)
    case("n=4 flat", [0.0, 1.0, 2.0, 3.0], [1.0, 1.0, 1.0, 1.0])
    case("n=4 rising", [0.0, 20.0, 40.0, 60.0], [1.0, 2.0, 4.0, 8.0])
    case("n=5 one huge", [0.0, 1.0, 2.0, 3.0, 4.0], [1.0, 1.0, 1e6, 1.0, 1.0])
    n = 400
    t = [i * 0.225 for i in range(n)]
    case("all values equal", t, [7.5] * n)
    case("tiny values", t, [1e-9 * (1.0 + 0.01 * (i % 3)) for i in range(n)])
    case("huge values", t, [1e6 * (1.0 - 0.001 * (i % 5)) for i in range(n)])
    case("step at the very start", t, [1.0] * 3 + [4.0] * (n - 3))
    case("step at the very end", t, [1.0] * (n - 3) + [4.0] * 3)
    case("two readings per level", t,
         [1.0 if (i // 2) % 2 else 3.0 for i in range(n)])
    case("one ramp, no plateau", t, [math.exp(0.01 * i) for i in range(n)])
    case("times at 3650", [3650.0 - (n - 1 - i) * 0.5 for i in range(n)],
         [2.0] * n)
    case("zero-width timestamps", [i * 1e-9 for i in range(n)], [2.0] * n)
    big = 30000
    tb = [i * 3650.0 / (big - 1) for i in range(big)]
    vb = [10.0 * math.exp(rng.gauss(0.0, 0.1)) *
          (3.0 if tb[i] > 2000.0 else 1.0) for i in range(big)]
    case("n=30000 step", tb, vb)
    vb2 = [10.0 * math.exp(rng.gauss(0.0, 0.1)) * math.exp(0.0005 * tb[i])
           for i in range(big)]
    case("n=30000 rise", tb, vb2)
    tb3 = [i * 1e-6 for i in range(big)]
    case("n=30000 one burst", tb3, [5.0] * big)
    vb4 = [0.05 if (i // 7) % 3 == 0 else 9.0 * math.exp(rng.gauss(0.0, 0.2))
           for i in range(big)]
    case("n=30000 duty cycled", tb, vb4)


if __name__ == "__main__":
    main()
