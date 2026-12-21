# P28-18 · Estimate the effect of tactical modifiers on combat spread

**Suggested agent IDs** 57, 40, 10

**Deliverable** Factorial combat balance scorecard

## Checking whether surrounding a defender applies a flanking bonus twice

Use paired seeded combat fixtures to measure cover, flank and encirclement separately. Compare forecast modifier lists against resolved damage before interpreting win rates.

## Quality scorecard

The balance designer owns a three-factor comparison. For each supported matchup, run the eight valid combinations of three independent flags over the same 100 trial seeds. If a combination is impossible under production rules, mark it excluded and test that rejection separately. Retain paired damage, median, interquartile range and legal scenario count.

## Worked example

The synthetic rule subtracts two damage for cover and grants the stronger of flank plus two or encirclement plus four. A base roll of ten with all flags active should resolve to twelve. A result of fourteen suggests both offensive bonuses were added. Check the modifier receipt even when rounding hides a difference.

## Acceptance check

Require zero forecast-versus-resolution mismatches under fixed inputs. Report exclusions and sample sizes per matchup. Compare paired outcomes before proposing balance changes. A matching aggregate win rate cannot override a failed stacking check.

## Reference

[Python statistics module](https://docs.python.org/3/library/statistics.html)
