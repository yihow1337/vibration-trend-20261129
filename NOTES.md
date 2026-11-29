# Vibration trend classification — rules as pseudo-code

## I/O
- Read every `*.in` in `$MAKEFUN_INPUT_DIR` (default `/input`): one UTF-8 JSON line
  `{"timestamps": [...], "values": [...]}`, equal length, 4..30000, times strictly
  increasing in `[0, 3650]`, values finite positive `<= 1e6`.
- Write `$MAKEFUN_OUTPUT_DIR/<stem>.out` (default `/output`): one JSON line with
  exactly `label` and `onset_time`. `onset_time` is a finite number inside
  `[t[0], t[-1]]` for a change label, `null` otherwise.

## Labels
- `sustained_rise` — baseline keeps rising through the end (linear, accelerating,
  two-stage, or decelerating but still rising).
- `step_stable` — baseline moves to a persistent higher plateau (abrupt, across an
  inactive period, or along a finite ramp); a brief overshoot is allowed.
  Onset = where the transition begins.
- `spike_recovery` — genuine multi-reading, multi-day elevation that peaks then
  recovers fully or mostly toward the earlier baseline.
- `no_change` — essentially unchanged, negligible drift included. Temporary
  effects alone are never a change.
- `insufficient_data` — rules A, B, C below.

## insufficient_data
- **A**: fewer than 15 active readings. Exclude low inactive readings, but count
  glitches that fall inside active periods.
- **B**: `last_active_t - first_active_t < 14`. Active glitches keep their
  timestamps. A or B wins over any shape.
- **C**: neither A nor B, and a clear upward departure *only at the very end* with
  2..5 elevated active readings after glitches are dropped, and
  `last_active_t - midpoint(last_pre_departure_active_t, first_elevated_tail_t) < 7`.
  Both time quantities come from the full active timestamps (glitches included).
  A restart transient, a return to an earlier high regime, or a lone glitch does
  not trigger C. An earlier confirmed change is classified as that change.

## Confirmation gate (a change label needs all of it)
```
n_active >= 15 and span_active >= 14
n_pre  = #{active t < onset} >= 6   and  last_pre_t  - first_active_t >= 10
n_post = #{active t >= onset} >= 7  and  last_active_t - first_post_t >= 14
spike: the post-onset group shows both the elevation and the recovery
```
Otherwise -> `insufficient_data` (dev-3 is exactly this: 28 post-onset readings
but only 5.2 days of span).

## Pipeline
```
x = log(v)                                  # amplitudes are multiplicative

1. floor split
   sort by value; consider every gap k in the sorted log values with
   low-share <= 0.62 and gap >= log(1.45); keep the widest gap whose low group
   is time-interleaved (an active reading exists before the first low and after
   the last low)  -> threshold T, low[i] = v[i] < T
   then trim a leading/trailing all-low run below median(active)/6.

2. glitches
   low runs of length 1 inside active stretches        -> low glitch
   low runs of length >= 2                             -> inactive period
   active i with x[i] - max(med(x[i-3..i-1]), med(x[i+1..i+3])) > log(2.5)
                                                       -> high glitch
   active timestamps  = everything not in an inactive period (A/B/C counts)
   clean series       = active minus glitches (all value analysis)

3. smooth: m[i] = median of x over a centred index window of 9

4. baseline B = median x over t <= t_clean[0] + 10 (>= 4 readings), refined to
   the pre-onset region once onset is known; wobble sb = MAD(m) there;
   delta = max(log(1.17), 3*sb)

5. elevated runs = maximal runs of m > B + delta; keep runs with >= 4 readings
   spanning >= 2.5 days, dropping a run that is only a restart transient or a
   return to a sustained earlier high regime

6. onset: on the window [0 .. peak of the first kept run] pick the changepoint c
   minimising  sum|x - med(x[:c])| + L1 residual of a line fit on x[c:];
   onset = (t[c-1] + t[c]) / 2  (it may fall in a gap)

7. label
   P = max m after c, E = median x over the final fifth of the post-onset span
   recovery = (P - E) / (P - B)
   recovery >= 0.5                        -> spike_recovery
   else diff2 = med(x, 2nd half of post) - med(x, 1st half of post)
        diff2 > max(0.12, 1.2*wob_post) and diff2 > 0.12*(P - B)
                                          -> sustained_rise
        else                              -> step_stable

8. no kept run -> tail check for rule C -> else no_change
9. apply the confirmation gate; failure -> insufficient_data
```

## Temporary effects to absorb
uneven/variable sampling and gaps of days to weeks; inactive periods logging a
low floor or nothing; restart transients that decay; a persistently higher
baseline after a restart *is* a step; recurring operating levels that mask or
mimic changes; isolated sensor glitches; daily/weekly cycles; heavy-tailed and
autocorrelated noise.
