# Rankings v2 dry run

2026-10-30

Switching the power rankings to the v2 formula (spec 006) would move 16 of 18 teams by 3 or more
spots in week 1, with no games behind the change. Almost all of that comes from replacing the
ESPN-based roster prior with xlift's fitted projections, not from each-category scoring.

## Summary

Each row re-ranks a week with nothing changed but the named piece. "Significant" uses the page's
mover threshold: 3 or more spots.

| Change applied | Avg move (spots) | Biggest move (spots) | Significant movers |
| --- | --- | --- | --- |
| Week 1: new performance only (category all-play) | 1.0 | 4 | 1 of 18 |
| Week 1: new roster prior only (xlift projections) | 5.0 | 9 | 14 of 18 |
| Week 1: full v2 (both) | 6.1 | 13 | 16 of 18 |
| Week 0: v2 prior vs the published draft ranking | 6.2 | 16 | 14 of 18 |

## Week 1 rankings: published (v1) vs new (v2)

The Lou Whoppers would be #1 under v2, and the published #1, Woo-Tang 4eva, would fall to 14th.
Week 1 weights performance at 0.25 and the roster prior at 0.75. Move is positive when a team
rises. Priors are expected win rates (0 to 1); CAW is the team's week-1 category all-play win rate,
the v2 performance input.

| Team | v1 rank | v2 rank | Move | v1 prior (ESPN) | v2 prior (xlift) | CAW |
| --- | --- | --- | --- | --- | --- | --- |
| The Lou Whoppers | 6 | 1 | +5 | 0.467 | 0.597 | 0.641 |
| Triton Aggies | 5 | 2 | +3 | 0.619 | 0.597 | 0.493 |
| Lebron’s Coach | 9 | 3 | +6 | 0.450 | 0.538 | 0.556 |
| #14th Scariest Team | 16 | 4 | +12 | 0.446 | 0.615 | 0.307 |
| Cade and friends | 11 | 5 | +6 | 0.452 | 0.527 | 0.549 |
| Elsie’s World | 2 | 6 | −4 | 0.678 | 0.531 | 0.520 |
| God's Favorite Danny | 12 | 7 | +5 | 0.346 | 0.469 | 0.699 |
| The Wongster | 18 | 8 | +10 | 0.306 | 0.556 | 0.366 |
| The best wongster | 7 | 9 | −2 | 0.528 | 0.493 | 0.549 |
| California Burritos | 4 | 10 | −6 | 0.541 | 0.453 | 0.634 |
| Peter Piper Picked a Pick&Roll | 14 | 11 | +3 | 0.477 | 0.508 | 0.422 |
| Isaac Destroyer of Worlds | 17 | 12 | +5 | 0.338 | 0.508 | 0.369 |
| WEE-TOO-TALL | 3 | 13 | −10 | 0.638 | 0.463 | 0.487 |
| Woo-Tang 4eva | 1 | 14 | −13 | 0.725 | 0.412 | 0.611 |
| Keyboard Cats | 8 | 15 | −7 | 0.560 | 0.420 | 0.536 |
| 🥭 smoothie’s team | 13 | 16 | −3 | 0.568 | 0.500 | 0.284 |
| Willy the baller | 15 | 17 | −2 | 0.385 | 0.422 | 0.454 |
| pau-erful slacker | 10 | 18 | −8 | 0.477 | 0.393 | 0.523 |

Only The best wongster and Willy the baller stay within 2 spots.

## Week 0 draft rankings: published vs v2 prior

Week 0 is the prior alone, so this shows the two projection sources head to head. Woo-Tang 4eva
goes from 1st to 17th and #14th Scariest Team from 13th to 1st.

| Team | Published rank | v2 rank | Move | Published prior | v2 prior |
| --- | --- | --- | --- | --- | --- |
| #14th Scariest Team | 13 | 1 | +12 | 0.431 | 0.615 |
| Triton Aggies | 5 | 2 | +3 | 0.593 | 0.597 |
| The Lou Whoppers | 11 | 3 | +8 | 0.466 | 0.597 |
| The Wongster | 3 | 4 | −1 | 0.639 | 0.556 |
| Lebron’s Coach | 14 | 5 | +9 | 0.426 | 0.538 |
| Elsie’s World | 2 | 6 | −4 | 0.662 | 0.531 |
| Cade and friends | 15 | 7 | +8 | 0.415 | 0.527 |
| Peter Piper Picked a Pick&Roll | 9 | 8 | +1 | 0.476 | 0.508 |
| Isaac Destroyer of Worlds | 16 | 9 | +7 | 0.339 | 0.508 |
| 🥭 smoothie’s team | 6 | 10 | −4 | 0.569 | 0.500 |
| The best wongster | 8 | 11 | −3 | 0.503 | 0.493 |
| God's Favorite Danny | 18 | 12 | +6 | 0.309 | 0.469 |
| WEE-TOO-TALL | 4 | 13 | −9 | 0.637 | 0.463 |
| California Burritos | 12 | 14 | −2 | 0.449 | 0.453 |
| Willy the baller | 17 | 15 | +2 | 0.331 | 0.422 |
| Keyboard Cats | 7 | 16 | −9 | 0.558 | 0.420 |
| Woo-Tang 4eva | 1 | 17 | −16 | 0.723 | 0.412 |
| pau-erful slacker | 10 | 18 | −8 | 0.474 | 0.393 |

The week-0 published prior differs slightly from week 1's, since rosters changed between the two
runs. The v2 prior is the same in both tables.

## Why the ranks move

The projection source drives the movement; each-category scoring barely changes anything. Swapping
only the performance measure moves one team 3+ spots. Swapping only the prior moves 14.

- **The two sources disagree about the league.** ESPN-based projections rate Woo-Tang 4eva the
  strongest roster (0.725). xlift's fitted model puts it 17th of 18 (0.412). The Wongster runs the
  opposite way: 0.306 vs 0.556.
- **The prior dominates early weeks.** It carries 75% of the score at week 1 and about half at
  week 3, so a disagreement between sources becomes a rank change.
- **The v2 prior is more compressed.** It spans 0.393 to 0.615, against 0.306 to 0.725 for v1.
  Smaller gaps between teams mean small differences reorder them more easily.

Open question: which source predicted week 1 better? One played week is too little to tell, but the
before/after comparison in the switching PR could score both against weeks 1 to 3.

## Recommendation

Re-rank the previous week under v2 and measure the first v2 week's movement against that
(option a). With 16 of 18 teams flagged, the weekly article would spend itself explaining movement
no game caused.

| Option | Effect in the first v2 week | Verdict |
| --- | --- | --- |
| (a) Recompute last week under v2 | Movement reflects only that week's games | Recommended |
| (b) Suppress movement for one week | No false movers, but no real ones either | Fallback |
| (c) Keep movement, add a one-time note | ~16 flagged movers with "no obvious culprit" | Not viable |

Option (a) needs the previous week's inputs and a projection set as of that week; both are already
archived or reproducible with an as-of fit.

## Limits

Treat the direction as solid and the exact ranks as approximate.

- **Rosters leak forward.** The v2 prior uses xlift's rosters as of about Oct 29, not the rosters
  at week 1, with projections fit as of Oct 26.
- **xlift as it stands.** It ran on xlift's working tree, including uncommitted spec-010 changes,
  with default settings.
- **One week.** Week 1 is the only week with games played.

Checks that passed: the archived v1 inputs reproduce the published week-1 ranks exactly, and the
18 teams' expected category wins sum to 1,377 (9 categories × 18 × 17 ÷ 2), as they must.
