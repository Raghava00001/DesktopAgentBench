| Condition | Trigger | First injection (s) | Step interval (s) | Chaos runs | With injection | Exposed | Exposure [95% CI] | Predicted | Median last step (s) | Injection-to-step lag (s) | Seed replay agrees | Clean runs with injection |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| timed_p0 | timed | 0.5-3 | 0 | 40 | 0 | 0 | 0.00 [0.00, 0.09] | 0.00 | 0.284 | - | 40/40 | 0/40 |
| timed_p0.25 | timed | 0.5-3 | 0.25 | 40 | 1 | 0 | 0.00 [0.00, 0.09] | 0.05 | 0.626 | - | 39/40 | 0/40 |
| timed_p0.5 | timed | 0.5-3 | 0.5 | 40 | 11 | 11 | 0.28 [0.16, 0.43] | 0.26 | 1.151 | 0.00-0.48 | 40/40 | 0/40 |
| timed_p1 | timed | 0.5-3 | 1 | 40 | 25 | 24 | 0.60 [0.45, 0.74] | 0.71 | 2.252 | 0.00-0.96 | 40/40 | 0/40 |
| timed_p1.5 | timed | 0.5-3 | 1.5 | 40 | 40 | 40 | 1.00 [0.91, 1.00] | 1.00 | 3.385 | 0.03-1.49 | 40/40 | 0/40 |
| timed_p2 | timed | 0.5-3 | 2 | 40 | 40 | 40 | 1.00 [0.91, 1.00] | 1.00 | 4.481 | 0.01-1.85 | 40/40 | 0/40 |
| step_p1 | step | at step 1 | 1 | 40 | 40 | 40 | 1.00 [0.91, 1.00] | - | 2.809 | 0.30-0.32 | - | 0/40 |
