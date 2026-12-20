#!/usr/bin/env python3
"""Futoshiki solver.

Reads a batch of Futoshiki puzzles and writes the unique solution of each.

Input format (whitespace separated integers):
    T
    For each puzzle:
        N K
        N rows of N integers (0 = empty, 1..N = given)
        K lines "r1 c1 r2 c2" (0-indexed) meaning grid[r1][c1] < grid[r2][c2]

Output: for each puzzle, N lines of N space-separated integers.

I/O modes:
    * If MAKEFUN_INPUT_DIR (fallback /input) contains .in files, each
      <id>.in is solved into MAKEFUN_OUTPUT_DIR (fallback /output)/<id>.out.
    * Otherwise the batch is read from stdin and written to stdout.

Algorithm
---------
Candidate bitmasks per cell with trail-based backtracking (no state copies):

* Inequality-chain bounds: the longest chain of "<" edges ending at a cell
  gives its minimum possible value, the longest chain starting at it gives
  its maximum; initial candidates are intersected with that range.
* Arc consistency on inequality edges, maintained through a work queue:
  when a cell's candidate set shrinks, every greater neighbour loses all
  values <= its minimum and every smaller neighbour loses all values
  >= its maximum.
* All-different propagation: an assigned value is removed from every
  row/column peer.
* Hidden singles: in each row/column, values occurring in exactly one
  candidate set (found with a seen-once/seen-twice bitmask sweep) are
  forced into that cell; a value occurring nowhere is a contradiction.
* Branching picks the unassigned cell with the fewest candidates (MRV),
  breaking ties by inequality degree.  Every mutation is recorded on a
  trail (cell, old mask, old value) so backtracking is a cheap unwind
  instead of copying candidate arrays at each node.
"""

import os
import sys

sys.setrecursionlimit(10000)

# Per-N precomputed structure: (peers, units, range_masks)
_STRUCTURE = {}


def _structure(n):
    cached = _STRUCTURE.get(n)
    if cached is not None:
        return cached
    peers = []
    for r in range(n):
        for c in range(n):
            ps = [r * n + cc for cc in range(n) if cc != c]
            ps += [rr * n + c for rr in range(n) if rr != r]
            peers.append(ps)
    units = [[r * n + c for c in range(n)] for r in range(n)]
    units += [[r * n + c for r in range(n)] for c in range(n)]
    # range_masks[lo][hi]: bits for values lo..hi inclusive (1-based values)
    range_masks = [[0] * (n + 2) for _ in range(n + 2)]
    for lo in range(1, n + 1):
        mask = 0
        for hi in range(lo, n + 1):
            mask |= 1 << (hi - 1)
            range_masks[lo][hi] = mask
    cached = (peers, units, range_masks)
    _STRUCTURE[n] = cached
    return cached


def solve_puzzle(n, givens, constraints):
    """Return the solved grid as a list of rows, or None if unsatisfiable.

    givens: flat list of n*n ints (0 = empty).
    constraints: list of (smaller_cell, greater_cell) flat indices.
    """
    peers, units, range_masks = _structure(n)
    cells = n * n
    full = (1 << n) - 1

    greater = [[] for _ in range(cells)]  # greater[a]: cells b with a < b
    smaller = [[] for _ in range(cells)]  # smaller[b]: cells a with a < b
    for a, b in constraints:
        if b not in greater[a]:
            greater[a].append(b)
            smaller[b].append(a)
    degree = [len(greater[i]) + len(smaller[i]) for i in range(cells)]

    # Longest inequality chains -> per-cell value bounds.
    # lower[i] = 1 + longest chain of "<" ending at i (edges into i).
    # upper[i] = n - longest chain of "<" starting at i (edges out of i).
    lower = [0] * cells
    upper = [0] * cells
    state = [0] * cells  # 0 unvisited, 1 in progress, 2 done

    def chain_in(i):
        if state[i] == 2:
            return lower[i]
        if state[i] == 1:
            return -10 ** 9  # cycle: inconsistent, bounds become useless
        state[i] = 1
        best = 1
        for a in smaller[i]:
            cand = chain_in(a) + 1
            if cand > best:
                best = cand
        state[i] = 2
        lower[i] = best
        return best

    state2 = [0] * cells

    def chain_out(i):
        if state2[i] == 2:
            return upper[i]
        if state2[i] == 1:
            return 10 ** 9
        state2[i] = 1
        best = n
        for b in greater[i]:
            cand = chain_out(b) - 1
            if cand < best:
                best = cand
        state2[i] = 2
        upper[i] = best
        return best

    cand = [0] * cells
    val = [0] * cells
    for i in range(cells):
        g = givens[i]
        if g:
            cand[i] = 1 << (g - 1)
        else:
            lo = chain_in(i)
            hi = chain_out(i)
            if lo < 1:
                lo = 1
            if hi > n:
                hi = n
            cand[i] = range_masks[lo][hi] if lo <= hi else 0

    # Pruning masks for inequality neighbours, indexed by a value v:
    #   keep_greater[v]: values > v ; keep_smaller[v]: values < v
    keep_greater = [full ^ ((1 << v) - 1) for v in range(n + 1)]
    keep_smaller = [(1 << (v - 1)) - 1 if v >= 1 else 0 for v in range(n + 2)]

    # Trail of mutations for cheap undo.
    t_cell = []
    t_mask = []
    t_val = []

    queue = []
    in_queue = bytearray(cells)
    # Units (rows 0..n-1, columns n..2n-1) whose candidate sets changed
    # since the last hidden-singles scan, as a bitmask.  Only dirty units
    # can have gained a hidden single, so clean units are never rescanned.
    # Initially every unit is dirty.
    dirty = [(1 << (2 * n)) - 1]
    unit_bits = [(1 << (i // n)) | (1 << (n + i % n)) for i in range(cells)]
    first_propagation = [True]

    def clear_queue():
        for i in queue:
            in_queue[i] = 0
        del queue[:]
        dirty[0] = 0

    def set_mask(i, new):
        """Shrink cand[i] to new. Return False on contradiction."""
        old = cand[i]
        if new == old:
            return True
        if new == 0:
            return False
        t_cell.append(i)
        t_mask.append(old)
        t_val.append(val[i])
        cand[i] = new
        dirty[0] |= unit_bits[i]
        if not in_queue[i]:
            in_queue[i] = 1
            queue.append(i)
        return True

    def propagate_queue():
        # Hot loop: set_mask/enqueue are inlined here to avoid a function
        # call per candidate shrink (hundreds per puzzle).
        cand_l, val_l = cand, val
        tc, tm, tv = t_cell.append, t_mask.append, t_val.append
        q_append = queue.append
        while queue:
            i = queue.pop()
            in_queue[i] = 0
            m = cand_l[i]
            if m == 0:
                clear_queue()
                return False
            if m & (m - 1) == 0:
                min_v = max_v = m.bit_length()
                if val_l[i] == 0:
                    val_l[i] = min_v
                    not_m = ~m
                    for p in peers[i]:
                        pm = cand_l[p]
                        if pm & m:
                            if pm == m:
                                clear_queue()
                                return False
                            tc(p)
                            tm(pm)
                            tv(val_l[p])
                            cand_l[p] = pm & not_m
                            dirty[0] |= unit_bits[p]
                            if not in_queue[p]:
                                in_queue[p] = 1
                                q_append(p)
            else:
                min_v = (m & -m).bit_length()  # smallest candidate value
                max_v = m.bit_length()          # largest candidate value
            # Inequality arc consistency from i's current bounds.
            keep = keep_greater[min_v]
            for b in greater[i]:
                bm = cand_l[b]
                new = bm & keep
                if new != bm:
                    if new == 0:
                        clear_queue()
                        return False
                    tc(b)
                    tm(bm)
                    tv(val_l[b])
                    cand_l[b] = new
                    dirty[0] |= unit_bits[b]
                    if not in_queue[b]:
                        in_queue[b] = 1
                        q_append(b)
            keep = keep_smaller[max_v]
            for a in smaller[i]:
                am = cand_l[a]
                new = am & keep
                if new != am:
                    if new == 0:
                        clear_queue()
                        return False
                    tc(a)
                    tm(am)
                    tv(val_l[a])
                    cand_l[a] = new
                    dirty[0] |= unit_bits[a]
                    if not in_queue[a]:
                        in_queue[a] = 1
                        q_append(a)
        return True

    def scan_hidden_singles():
        """Force hidden singles in dirty rows/columns only.

        Return 1 if any cell was forced, 0 if none, -1 on contradiction.
        """
        pending = dirty[0]
        dirty[0] = 0
        changed = 0
        while pending:
            bit_u = pending & -pending
            pending ^= bit_u
            unit = units[bit_u.bit_length() - 1]
            once = 0
            twice = 0
            for i in unit:
                m = cand[i]
                twice |= once & m
                once |= m
            if once != full:
                return -1  # some value has no home in this unit
            singles = once & ~twice
            while singles:
                bit = singles & -singles
                singles ^= bit
                target = -1
                for i in unit:
                    if cand[i] & bit:
                        target = i
                        break
                if target < 0:
                    return -1
                if cand[target] != bit:
                    if not set_mask(target, bit):
                        return -1
                    changed = 1
        return changed

    def propagate_all():
        if first_propagation[0]:
            first_propagation[0] = False
            # Chain bounds are already arc-consistent, so initially only
            # single-candidate cells (givens and bound-forced cells) can
            # prune anything; enqueueing all cells would be wasted work.
            clear_queue()
            dirty[0] = (1 << (2 * n)) - 1
            for i in range(cells):
                m = cand[i]
                if m & (m - 1) == 0:
                    in_queue[i] = 1
                    queue.append(i)
        while True:
            if not propagate_queue():
                return False
            if not dirty[0]:
                return True
            if scan_hidden_singles() < 0:
                clear_queue()
                return False
            if not queue and not dirty[0]:
                return True

    def undo(checkpoint):
        while len(t_cell) > checkpoint:
            i = t_cell.pop()
            cand[i] = t_mask.pop()
            val[i] = t_val.pop()

    def search(_max_degree=max(degree)):
        # MRV branching, tie-broken by inequality degree.
        best = -1
        best_count = n + 1
        best_degree = -1
        for i, m in enumerate(cand):
            if val[i] == 0:
                count = m.bit_count()
                if count < best_count or (
                    count == best_count and degree[i] > best_degree
                ):
                    best = i
                    best_count = count
                    best_degree = degree[i]
                    if count == 2 and degree[i] == _max_degree:
                        break
        if best < 0:
            return True  # every cell assigned
        checkpoint = len(t_cell)
        mask = cand[best]
        while mask:
            bit = mask & -mask
            mask ^= bit
            if set_mask(best, bit) and propagate_all() and search():
                return True
            undo(checkpoint)
        return False

    if not propagate_all():
        return None
    if not search():
        return None
    return [val[r * n:(r + 1) * n] for r in range(n)]


def solve_batch(data):
    """Solve one batch (bytes of whitespace-separated ints) -> output text."""
    nums = list(map(int, data.split()))
    if not nums:
        return ""
    pos = 0
    t = nums[pos]
    pos += 1
    out_lines = []
    for _ in range(t):
        n = nums[pos]
        k = nums[pos + 1]
        pos += 2
        givens = nums[pos:pos + n * n]
        pos += n * n
        constraints = []
        for _ in range(k):
            r1, c1, r2, c2 = nums[pos:pos + 4]
            pos += 4
            constraints.append((r1 * n + c1, r2 * n + c2))
        grid = solve_puzzle(n, givens, constraints)
        if grid is None:
            # Spec guarantees a unique solution; emit givens unchanged
            # rather than crashing if that promise is ever broken.
            grid = [givens[r * n:(r + 1) * n] for r in range(n)]
        for row in grid:
            out_lines.append(" ".join(map(str, row)))
    return "\n".join(out_lines) + "\n"


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    names = []
    if os.path.isdir(in_dir):
        names = sorted(f for f in os.listdir(in_dir) if f.endswith(".in"))
    if names:
        os.makedirs(out_dir, exist_ok=True)
        for name in names:
            with open(os.path.join(in_dir, name), "rb") as fh:
                result = solve_batch(fh.read())
            out_path = os.path.join(out_dir, name[:-3] + ".out")
            with open(out_path, "w") as fh:
                fh.write(result)
    else:
        data = sys.stdin.buffer.read()
        if data.strip():
            sys.stdout.write(solve_batch(data))


if __name__ == "__main__":
    main()
