# Prompt Bench: triage · 2026-12-10 · model gpt-4o-mini

## Dev (20 cases)

| Variant | Accuracy | P50 latency | Cost per 100 | Verdict |
| --- | --- | --- | --- | --- |
| v1 · baseline | 65% | 1.1 s | $0.00 | Starting point |
| v2 · + contract | 75% | 1.1 s | $0.00 | Improvement; below bar |
| v3 · + 3 examples | 90% | 0.9 s | $0.01 | Winner |
| v4 · + reasoning | 70% | 1.5 s | $0.01 | Improvement; below bar |
| v5 · short | 65% | 0.9 s | $0.00 | Below decision bar |

**DECIDE** — Set the bar first: accuracy ≥ 85%, p50 ≤ 2.0 s, then choose the cheapest variant that clears it.

### Dev diagnostics

| Variant | Valid | Severity | Team | Output tokens |
| --- | --- | --- | --- | --- |
| v1 · baseline | 100% | 75% | 85% | 9.0 |
| v2 · + contract | 100% | 90% | 85% | 9.0 |
| v3 · + 3 examples | 100% | 95% | 95% | 9.0 |
| v4 · + reasoning | 95% | 85% | 80% | 55.5 |
| v5 · short | 100% | 75% | 90% | 9.0 |

## Held-out (10 cases, selected variant and baseline only)

| Variant | Accuracy | P50 latency | Cost per 100 | Verdict |
| --- | --- | --- | --- | --- |
| v1 · baseline | 90% | 0.9 s | $0.00 | Baseline |
| v3 · + 3 examples | 100% | 0.9 s | $0.01 | Selected on dev |

## Winner: v3 · + 3 examples

The winner clears the dev accuracy and latency bar and is the cheapest eligible variant. Held-out was scored once for the winner and baseline only.

Prompt ids: triage@v1#e3be6d13, triage@v2#13af6467, triage@v3#2e1588d1+examples:k3, triage@v4#4d92d362, triage@v5#2f88cde7
