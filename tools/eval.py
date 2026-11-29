"""Run main.py over a case pack and check every answer with the kit's checker.

    python3 tools/eval.py                 # the public examples
    python3 tools/eval.py tmp/synth       # a generated pack (input/ + reference/)

A pack is a directory holding input/<id>.in and reference/<id>.out.
"""

import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(os.path.dirname(HERE), "kit")
EXAMPLES = os.path.join(KIT, "examples")
CHECKER = os.path.join(EXAMPLES, "reference", "checker", "main.ts")
CAP_MS = 1200.0


def run_pack(pack, verbose=True):
    inp = os.path.join(pack, "input")
    ref = os.path.join(pack, "reference")
    work = os.path.join(HERE, "tmp", "eval")
    shutil.rmtree(work, ignore_errors=True)
    ids = sorted(f[:-3] for f in os.listdir(inp) if f.endswith(".in"))
    passed, slow, bad = 0, [], []
    for cid in ids:
        cin = os.path.join(work, cid, "in")
        cout = os.path.join(work, cid, "out")
        os.makedirs(cin)
        os.makedirs(cout)
        shutil.copyfile(os.path.join(inp, cid + ".in"), os.path.join(cin, cid + ".in"))
        env = dict(os.environ, MAKEFUN_INPUT_DIR=cin, MAKEFUN_OUTPUT_DIR=cout)
        t0 = time.perf_counter()
        proc = subprocess.run([sys.executable, os.path.join(HERE, "main.py")],
                              env=env, capture_output=True)
        ms = (time.perf_counter() - t0) * 1000.0
        if ms > CAP_MS:
            slow.append((cid, ms))
        got = os.path.join(cout, cid + ".out")
        if proc.returncode != 0:
            bad.append((cid, "crash: " + proc.stderr.decode()[-300:], ms))
            continue
        chk = subprocess.run(["node", CHECKER, os.path.join(inp, cid + ".in"),
                              os.path.join(ref, cid + ".out"), got], capture_output=True)
        if chk.returncode == 0:
            passed += 1
        else:
            answer = open(got).read().strip() if os.path.exists(got) else "<none>"
            want = open(os.path.join(ref, cid + ".out")).read().strip()
            bad.append((cid, "%s | got %s want %s" % (chk.stderr.decode().strip(),
                                                      answer, want), ms))
    if verbose:
        if os.environ.get("EVAL_QUIET") != "1":
            for cid, why, ms in bad:
                print("FAIL %-26s %6.0fms  %s" % (cid, ms, why))
        for cid, ms in slow:
            print("SLOW %-26s %6.0fms" % (cid, ms))
        tally = {}
        for cid in ids:
            key = "-".join(cid.split("-")[2:]) or cid
            tally.setdefault(key, [0, 0])[1] += 1
        for cid, why, _ in bad:
            key = "-".join(cid.split("-")[2:]) or cid
            tally[key][0] += 1 if "label" in why else 0
        for cid in ids:
            key = "-".join(cid.split("-")[2:]) or cid
        for cid, why, _ in bad:
            key = "-".join(cid.split("-")[2:]) or cid
            tally[key].append(why.split("|")[0].strip()[:12])
        for key in sorted(tally):
            row = tally[key]
            onset = len([w for w in row[2:] if w.startswith("onset")])
            print("  %-16s %3d/%-3d  label-wrong=%d onset-off=%d"
                  % (key, row[1] - len(row[2:]), row[1], row[0], onset))
        print("%s: %d/%d passed" % (os.path.basename(pack.rstrip("/")), passed, len(ids)))
    return passed, len(ids), bad


def main():
    packs = sys.argv[1:] or [EXAMPLES]
    total = hit = 0
    for p in packs:
        a, b, _ = run_pack(p)
        hit += a
        total += b
    if len(packs) > 1:
        print("all: %d/%d passed" % (hit, total))
    return 0 if hit == total else 1


if __name__ == "__main__":
    sys.exit(main())
