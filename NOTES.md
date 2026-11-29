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
   sort by value; take the widest gap in the sorted log values with
   low-share <= 0.62 and gap >= log(1.45), keeping only a low group that is
   interleaved in time: >= 3 active readings before the last low reading and
   >= 3 after the first.  That admits an inactive period in the middle and a
   recurring low operating level (dev-7, dev-8) but rejects the quiet half of a
   plain step, whose low group is a solid prefix.  Then trim a purely
   leading/trailing all-low run below median(active)/6.

2. glitches
   low runs of length 1 inside active stretches        -> low glitch
   low runs of length >= 2, or touching an end         -> inactive period
   active i more than log(2.5) above max, or below min, of
   med(x[i-3..i-1]) and med(x[i+1..i+3])               -> glitch
   active timestamps  = everything not in an inactive period (A/B/C counts)
   clean series       = active minus glitches (all value analysis)

3. m[i] = median of x over a centred window of 9 readings (not of days:
   density varies hugely inside one series).  sigma = MAD(x - m).

4. B = median x over the opening window (t <= t[0]+12, at least 8 readings,
   at most a third of the series).  A confirmed change has >= 6 active readings
   over >= 10 days strictly before its onset, so that window is always
   pre-change -- no fitting needed to anchor it.

5. the departure = the peak of m and the region around it
   pk = argmax m;  rise = m[pk] - B
   i0..j0 = the run through pk with m > B + 0.45*rise   (its level)
   lo..hi = the run through pk with m > B + 0.25*rise   (its extent)
   top = med x over i0..j0;  step = top - B

6. two passes: pass 1 uses the opening window's baseline to find the departure
   and the onset, pass 2 re-estimates B over the whole pre-onset region
   (B <- min(B, med x[:onset])) and its band.  An early restart transient
   biases a short window; a long one cannot be trusted until onset is known.

7. genuine change requires all of
   step > max(log(1.17), 4*se)        se = sigma*sqrt(1/n_hot + 1/n_pre)
   hi - lo >= 4 readings over >= 2.5 days (5 after a restart)
   no sustained earlier stretch (5 readings, 3 days) within 30% of the
   departure's own height -- the return to an earlier high regime

8. onset = median of three readings of the same instant, which fail in
   different directions:
     fit  the changepoint minimising least squares over two rival shapes, a
          level step and a ramp continuous with the old level, scanned in both
          the amplitude and the log domain (a rise straight in one is bent in
          the other) and scored as a share of the total spread
     wb   walking back from i0 while m stays above the old baseline's own
          highest point -- when the baseline first leaves its band
     jump the break where med(next 5) - med(previous 5) is largest

9. label, with E = med x over the final fifth of the post-onset span
   rec = (top - E) / step
   rec >= 0.40                            -> spike_recovery
   else drift = med(2nd half of post) - med(1st half of post)
        drift > max(0.10, 3.5*de) and drift > 0.10*rise
                                          -> sustained_rise
        else                              -> step_stable

10. not genuine -> rule C tail check -> else no_change
11. genuine -> confirmation gate; failure -> insufficient_data
12. the answer is written whatever happens: anything unforeseen falls back to
    no_change, and a change onset is clamped into [t[0], t[-1]].  A crash loses
    the case outright, a valid answer still has a chance of being the right one.
```

## Measured locally
- the 8 public examples: 8/8 through the kit's own checker
- 600 synthetic cases over two seeds: 488/600, and per label
  insufficient_data 94%, no_change 93%, spike_recovery 86%, step_stable 81%,
  sustained_rise 54% (its losses are mostly onset, not label)
- worst time 121 ms at 30000 readings, against a 1.2 s cap
- `main.py` run twice over the examples gives byte-identical output

The weak spot is the onset of a gradual `sustained_rise`: the true onset is where
growth begins, which is by construction almost invisible there, so it has to be
extrapolated. Two tempting fixes were tried and rejected because they break real
ground truth: fitting only the early climb (destroys dev-4, too little data after
the break) and shifting the onset earlier by a constant (destroys dev-1).

## Temporary effects to absorb
uneven/variable sampling and gaps of days to weeks; inactive periods logging a
low floor or nothing; restart transients that decay; a persistently higher
baseline after a restart *is* a step; recurring operating levels that mask or
mimic changes; isolated sensor glitches; daily/weekly cycles; heavy-tailed and
autocorrelated noise.
