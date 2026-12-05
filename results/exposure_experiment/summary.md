| Condition | Trigger | First injection (s) | Step interval (s) | Chaos runs | With injection | Exposed | Exposure [95% CI] | Predicted | Median last step (s) | Injection-to-step lag (s) | Seed replay agrees | Clean runs with injection |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v1_timed | timed | 15-45 | 1 | 40 | 0 | 0 | 0.00 [0.00, 0.09] | 0.00 | 2.111 | - | 40/40 | 0/40 |
| timed_unpaced | timed | 0.5-3 | 0 | 40 | 0 | 0 | 0.00 [0.00, 0.09] | 0.04 | 0.566 | - | 40/40 | 0/40 |
| timed_paced | timed | 0.5-3 | 1 | 40 | 21 | 21 | 0.53 [0.38, 0.67] | 0.63 | 2.068 | 0.00-0.99 | 40/40 | 0/40 |
| step | step | at step 1 | 0 | 40 | 40 | 40 | 1.00 [0.91, 1.00] | - | 0.712 | 0.30-0.31 | - | 0/40 |
