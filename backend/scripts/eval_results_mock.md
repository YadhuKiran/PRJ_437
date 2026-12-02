| Metric | Value |
|---|---|
| Provider | `mock` |
| Evaluated / Total | 41 / 41 (errors: 0) |
| Overall Level Accuracy | 28/41 (68.3%) |
| HIGH Recall | 3/6 (50.0%) |

| Indicator | Precision | Recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| death_threat | 0.833 | 0.769 | 0.800 | 10 | 2 | 3 |
| weapon | 1.000 | 0.875 | 0.933 | 7 | 0 | 1 |
| immediate | 0.300 | 0.375 | 0.333 | 3 | 7 | 5 |
| recurring | 0.875 | 0.467 | 0.609 | 7 | 1 | 8 |
| stalking | 1.000 | 0.833 | 0.909 | 5 | 0 | 1 |
| tech | 0.857 | 1.000 | 0.923 | 6 | 1 | 0 |

| Expected \ Predicted | LOW | MEDIUM | HIGH |
|---|---|---|---|
| LOW | 21 | 3 | 0 |
| MEDIUM | 6 | 4 | 1 |
| HIGH | 1 | 2 | 3 |

| Language | Correct | Total | Accuracy |
|---|---|---|---|
| en | 22 | 31 | 71.0% |
| hi | 6 | 10 | 60.0% |

| Category | Correct | Total | Accuracy |
|---|---|---|---|
| ambiguous | 1 | 2 | 50.0% |
| clear | 9 | 17 | 52.9% |
| low | 7 | 7 | 100.0% |
| medium | 3 | 5 | 60.0% |
| negation | 7 | 8 | 87.5% |
| third_party | 1 | 2 | 50.0% |

| Case ID | Lang | Category | Expected | Predicted |
|---|---|---|---|---|
| EV-003 | en | clear | HIGH (80) | LOW (25) |
| EV-007 | en | clear | MEDIUM (50) | LOW (25) |
| EV-008 | en | clear | HIGH (70) | MEDIUM (55) |
| EV-010 | en | clear | MEDIUM (55) | LOW (0) |
| EV-011 | en | clear | MEDIUM (45) | LOW (15) |
| EV-012 | en | clear | MEDIUM (50) | LOW (25) |
| EV-025 | en | medium | LOW (25) | MEDIUM (30) |
| EV-029 | en | ambiguous | LOW (0) | MEDIUM (55) |
| EV-030 | hi | clear | MEDIUM (50) | HIGH (75) |
| EV-032 | hi | clear | MEDIUM (50) | LOW (25) |
| EV-036 | hi | negation | LOW (0) | MEDIUM (55) |
| EV-038 | hi | medium | MEDIUM (30) | LOW (5) |
| EV-040 | en | third_party | HIGH (80) | MEDIUM (55) |
