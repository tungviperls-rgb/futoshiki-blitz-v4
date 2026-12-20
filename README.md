[![make.fun · u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989](https://make.fun/badge/u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989.svg)](https://make.fun/bounty/u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989)
[![rank](https://make.fun/badge/u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989/tungviperls-rgb/futoshiki-blitz-v4/rank.svg)](https://make.fun/bounty/u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989)
[![reward](https://make.fun/badge/u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989/tungviperls-rgb/futoshiki-blitz-v4/reward.svg)](https://make.fun/bounty/u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-futoshiki-blitz-fastest-inequality-grid-e089a989)

# Futoshiki Blitz v4

A fast Futoshiki solver in pure Python (3.13). It reads a batch of puzzles
and writes the unique solution of each: every row and column contains
`1..N` exactly once and every inequality constraint holds.

## Input / output

Input is whitespace-separated integers:

```
T
N K
<N rows of N integers: 0 = empty, 1..N = given>
<K lines "r1 c1 r2 c2" (0-indexed), meaning grid[r1][c1] < grid[r2][c2]>
... repeated T times, 4 <= N <= 8
```

Output is, per puzzle, `N` lines of `N` space-separated integers.

Two I/O modes:

- **File mode** — if `MAKEFUN_INPUT_DIR` (fallback `/input`) contains
  `.in` files, each `<id>.in` is solved into
  `MAKEFUN_OUTPUT_DIR` (fallback `/output`) as `<id>.out`.
- **stdin/stdout mode** — otherwise the batch is read from stdin and the
  solutions are written to stdout:

```bash
python3 main.py < sample.txt
```

## Algorithm

Candidate bitmasks per cell with trail-based backtracking — no state
copies at search nodes:

- **Inequality-chain bounds**: the longest chain of `<` edges ending at a
  cell gives its minimum possible value, the longest chain starting at it
  gives its maximum; initial candidates are intersected with that range
  before search begins.
- **Arc consistency** on inequality edges through a work queue: when a
  cell's candidates shrink, greater neighbours lose every value
  `<=` its minimum and smaller neighbours lose every value `>=` its
  maximum.
- **All-different propagation**: an assigned value is removed from all
  row/column peers immediately.
- **Hidden singles**: each row/column is swept with a
  seen-once/seen-twice bitmask trick; a value that fits in exactly one
  cell is forced there, and a value with no home is a contradiction.
- **MRV branching** (fewest candidates first, ties broken by inequality
  degree), with every mutation recorded on a trail
  `(cell, old mask, old value)` so backtracking is a cheap unwind.

This combination is aimed at the hard end of the range — `N = 8` puzzles
with few givens and many inequalities — where chain bounds plus arc
consistency collapse most of the grid before any guessing, and the trail
keeps the remaining search nodes allocation-light.

## License

MIT — see [LICENSE](LICENSE).

Entry for the make.fun bounty above (ref=hvyk3bng).
