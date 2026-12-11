"""Exact 0/1 knapsack batch solver (stdlib only, deterministic).

Reads the single /input/*.in batch, writes one exact optimum per case to
/output/<id>.out.  Per case the cheapest exact method is chosen:

* everything fits          -> sum of values
* uniform weights / values -> C-speed sort
* capacity DP / value DP   -> SWAR: one Python big int holds one lane per
  capacity (resp. per value); each item transition is a handful of C-level
  big-int ops, with a guard bit per lane driving a branchless per-lane
  max-select.  No Python loop over capacities or values.
* n <= ~30                 -> meet-in-the-middle, Pareto-pruned halves
* anything else            -> exact Pareto-frontier DP (fallback)

SWAR lane layout: lane i occupies bits [i*B, (i+1)*B).  B is chosen so a
valid lane value always fits below the guard bit 2**(B-1); lane arithmetic
therefore never carries into a neighbouring lane.  For lanes a (current)
and c (candidate), t = a + guard - c has its guard bit set exactly where
a >= c, and expanding that bit to the lane's value bits gives the select
mask for max(a, c).
"""

import os
from bisect import bisect_right
from itertools import accumulate


def _ones(lanes, bits):
    """Pattern with a 1 at the base of every lane, built by doubling."""
    ones = 1
    filled = 1
    while filled < lanes:
        step = filled if filled <= lanes - filled else lanes - filled
        ones |= ones << (step * bits)
        filled += step
    return ones


_PATTERN_CACHE = {}


def _patterns(lanes, bits):
    """(ones, guard) lane patterns, cached across cases when small."""
    key = (lanes, bits)
    cached = _PATTERN_CACHE.get(key)
    if cached is None:
        ones = _ones(lanes, bits)
        cached = (ones, ones << (bits - 1))
        if lanes * bits <= 65536 and len(_PATTERN_CACHE) < 512:
            _PATTERN_CACHE[key] = cached
    return cached


def _cap_by_weight(ws, vs, cap_w):
    """Keep, per weight w, only the top cap_w//w values.

    A feasible set holds at most cap_w//w items of weight w, and swapping
    them for the highest-valued ones of that weight never hurts, so an
    optimum survives inside the kept set.
    """
    groups = {}
    for w, v in zip(ws, vs):
        group = groups.get(w)
        if group is None:
            groups[w] = [v]
        else:
            group.append(v)
    kept_w = []
    kept_v = []
    for w, vals in groups.items():
        limit = cap_w // w
        if len(vals) > limit:
            vals = sorted(vals, reverse=True)[:limit]
        kept_w += [w] * len(vals)
        kept_v += vals
    return kept_w, kept_v


def _cap_by_value(ws, vs, cap_w):
    """Keep, per value v, only the lightest items that could ever coexist.

    If the lightest t+1 items of value v already exceed the capacity, no
    feasible set contains t+1 of them; replacing the value-v items of an
    optimum by the lightest ones of that value never hurts.
    """
    groups = {}
    for w, v in zip(ws, vs):
        group = groups.get(v)
        if group is None:
            groups[v] = [w]
        else:
            group.append(w)
    kept_w = []
    kept_v = []
    for v, weights in groups.items():
        weights.sort()
        total = 0
        count = 0
        for w in weights:
            total += w
            if total > cap_w:
                break
            count += 1
        kept_w += weights[:count]
        kept_v += [v] * count
    return kept_w, kept_v


def _dp_capacity(ws, vs, cap_w):
    """SWAR DP over capacities.

    Lane i holds the best value within capacity cap_w - i (reverse
    order), so an item transition shifts right and the lanes for
    capacities below the item weight correctly receive 0 -- no mask
    for overflow lanes is needed.  The answer ends in lane 0.
    """
    if len(ws) > 2 * (cap_w + 1):
        ws, vs = _cap_by_weight(ws, vs, cap_w)
        if sum(ws) <= cap_w:
            return sum(vs)
    # A lane holds at most cap_w // min_weight items, so its value is at
    # most the sum of that many largest values -- often a tighter bound
    # (hence narrower lanes) than the total value.
    bound = sum(vs)
    take = cap_w // min(ws)
    if 2 * take < len(vs):
        bound = min(bound, sum(sorted(vs, reverse=True)[:take]))
    bits = bound.bit_length() + 1
    lanes = cap_w + 1
    ones, guard = _patterns(lanes, bits)
    # Cache v * ones when lanes are wide enough for the multiply to hurt;
    # cap the cache so distinct values cannot blow up memory.
    cache = {} if lanes * bits > 8192 else None
    cache_limit = max(16, 2_000_000 // max(1, lanes * bits // 8))
    dp = 0
    for w, v in zip(ws, vs):
        if cache is None:
            v_ones = v * ones
        else:
            v_ones = cache.get(v)
            if v_ones is None:
                v_ones = v * ones
                if len(cache) < cache_limit:
                    cache[v] = v_ones
        # Add v to every source lane first, then shift right into the
        # lane for the larger capacity that spends w on this item.
        cand = (dp + v_ones) >> (w * bits)
        t = dp + guard - cand
        mask = t & guard
        mask -= mask >> (bits - 1)
        dp = cand ^ ((dp ^ cand) & mask)
    return dp & ((1 << (bits - 1)) - 1)


def _dp_value(ws, vs, cap_w):
    """SWAR DP over values.

    Lane i holds the best slack for exact value total_v - i (reverse
    order, so transitions shift right and lanes below the item value
    correctly receive 0).  Slack is stored as cap_w + 1 - min_weight,
    or 0 when that value is unreachable (or only reachable overweight),
    so the transition is a per-lane saturating subtraction of the item
    weight followed by a per-lane max.
    """
    total_v = sum(vs)
    if len(ws) > 2 * (total_v + 1):
        ws, vs = _cap_by_value(ws, vs, cap_w)
        if sum(ws) <= cap_w:
            return sum(vs)
        total_v = sum(vs)
    bits = (cap_w + 1).bit_length() + 1
    lanes = total_v + 1
    ones, guard = _patterns(lanes, bits)
    cache = {} if lanes * bits > 8192 else None
    cache_limit = max(16, 2_000_000 // max(1, lanes * bits // 8))
    # Exact value 0 (empty set, full slack) sits in the top lane.
    dp = (cap_w + 1) << (total_v * bits)
    for w, v in zip(ws, vs):
        if cache is None:
            w_ones = w * ones
        else:
            w_ones = cache.get(w)
            if w_ones is None:
                w_ones = w * ones
                if len(cache) < cache_limit:
                    cache[w] = w_ones
        dp_guard = dp + guard
        t = dp_guard - w_ones
        mask = t & guard
        mask -= mask >> (bits - 1)
        # t & mask = slack - w where slack >= w, else 0; shifting right
        # moves it to the lane for the value increased by v.
        cand = (t & mask) >> (v * bits)
        t = dp_guard - cand
        mask = t & guard
        mask -= mask >> (bits - 1)
        dp = cand ^ ((dp ^ cand) & mask)
    # Guard bit of dp + guard - ones is set exactly where slack >= 1;
    # the lowest such lane is the highest reachable exact value.
    reachable = (dp + guard - ones) & guard
    lowest = (reachable & -reachable).bit_length() - bits
    return total_v - lowest // bits


def _pruned_subsets(ws, vs, cap_w):
    """All subset (weight, -value) pairs within capacity, Pareto-pruned.

    Returned sorted by weight ascending with values strictly increasing,
    so the last entry fitting a remaining capacity is the best partner.
    Storing -value makes the plain tuple sort order by weight asc then
    value desc with no key function.
    """
    def prune(pairs):
        pairs.sort()
        pruned = []
        best_v = -1
        for w, neg_v in pairs:
            if -neg_v > best_v:
                best_v = -neg_v
                pruned.append((w, neg_v))
        return pruned

    pairs = [(0, 0)]
    prune_ok = True
    for w, v in zip(ws, vs):
        pairs += [(x + w, y - v) for x, y in pairs if x + w <= cap_w]
        # Prune mid-enumeration once the list grows: on typical data the
        # frontier is tiny next to 2**(n/2), so this collapses the work.
        # If a prune barely shrinks the list, stop paying for sorts.
        if prune_ok and len(pairs) > 2048:
            before = len(pairs)
            pairs = prune(pairs)
            if len(pairs) * 2 > before:
                prune_ok = False
    return prune(pairs)


def _meet_in_the_middle(ws, vs, cap_w):
    half = len(ws) // 2
    left = _pruned_subsets(ws[:half], vs[:half], cap_w)
    right = _pruned_subsets(ws[half:], vs[half:], cap_w)
    if len(left) > len(right):
        left, right = right, left
    right_w = [w for w, _ in right]
    right_v = [-neg_v for _, neg_v in right]
    best = 0
    for w, neg_v in left:
        idx = bisect_right(right_w, cap_w - w) - 1
        total = -neg_v + right_v[idx]
        if total > best:
            best = total
    return best


def _pareto_frontier(ws, vs, cap_w):
    """Exact fallback: maintain the nondominated (weight, value) frontier."""
    frontier = [(0, 0)]
    for w, v in zip(ws, vs):
        merged = frontier + [(x + w, y + v) for x, y in frontier
                              if x + w <= cap_w]
        merged.sort()
        frontier = []
        best_v = -1
        for x, y in merged:
            if y > best_v:
                best_v = y
                frontier.append((x, y))
    return frontier[-1][1]


def _solve_case(ws, vs, cap_w):
    base = 0
    if ws and min(ws) < 0:
        # Negative weights (not expected, but stay exact): start from
        # taking every such item, which expands the capacity, and turn
        # dropping one into an ordinary positive-weight item.
        tw = []
        tv = []
        for w, v in zip(ws, vs):
            if w < 0:
                base += v
                cap_w -= w
                tw.append(-w)
                tv.append(-v)
            else:
                tw.append(w)
                tv.append(v)
        ws, vs = tw, tv
    fw = fv = None
    if len(ws) > 80:
        # Large clean case (the usual generated shape): C-speed stats
        # replace the per-item Python filter loop entirely.
        min_w = min(ws)
        max_w = max(ws)
        min_v = min(vs)
        max_v = max(vs)
        if min_w > 0 and max_w <= cap_w and min_v > 0:
            fw, fv = ws, vs
            sum_w = sum(fw)
            sum_v = sum(fv)
    if fw is None:
        fw = []
        fv = []
        for w, v in zip(ws, vs):
            if v <= 0:
                continue
            if w <= 0:
                # Free value (zero weight; negatives handled above).
                base += v
            elif w <= cap_w:
                fw.append(w)
                fv.append(v)
        if not fw:
            return base
        min_w = min(fw)
        max_w = max(fw)
        min_v = min(fv)
        max_v = max(fv)
        sum_w = sum(fw)
        sum_v = sum(fv)
    n = len(fw)
    if sum_w <= cap_w:
        return base + sum_v
    if min_w == max_w:
        take = cap_w // fw[0]
        return base + sum(sorted(fv, reverse=True)[:take])
    if min_v == max_v:
        prefix = list(accumulate(sorted(fw)))
        return base + bisect_right(prefix, cap_w) * fv[0]

    # Rough cost model in limb-op units, plus a per-item Python overhead
    # term for the SWAR loops and a per-subset term for MITM.
    cap_bits = (cap_w + 1) * (sum_v.bit_length() + 1)
    val_bits = (sum_v + 1) * ((cap_w + 1).bit_length() + 1)
    cap_cost = n * (cap_bits // 30 + 40) if cap_w <= 4_000_000 else None
    val_cost = n * (val_bits // 30 + 40) if sum_v <= 4_000_000 else None
    mitm_cost = (1 << ((n + 1) // 2)) * 12 if n <= 36 else None

    best_cost = None
    method = None
    for cost, name in ((cap_cost, "cap"), (val_cost, "val"),
                       (mitm_cost, "mitm")):
        if cost is not None and (best_cost is None or cost < best_cost):
            best_cost = cost
            method = name
    if method is None or best_cost > 80_000_000:
        return base + _pareto_frontier(fw, fv, cap_w)
    if method == "cap":
        return base + _dp_capacity(fw, fv, cap_w)
    if method == "val":
        return base + _dp_value(fw, fv, cap_w)
    return base + _meet_in_the_middle(fw, fv, cap_w)


def main():
    names = [name for name in os.listdir("/input") if name.endswith(".in")]
    if not names:
        names = os.listdir("/input")
    name = sorted(names)[0]
    with open("/input/" + name, "rb") as handle:
        data = list(map(int, handle.read().split()))

    answers = []
    pos = 0
    if data:
        cases = data[0]
        pos = 1
        for _ in range(cases):
            n = data[pos]
            cap_w = data[pos + 1]
            pos += 2
            ws = data[pos:pos + 2 * n:2]
            vs = data[pos + 1:pos + 2 * n:2]
            pos += 2 * n
            answers.append(str(_solve_case(ws, vs, cap_w)))

    os.makedirs("/output", exist_ok=True)
    out_name = name[:-3] if name.endswith(".in") else name
    with open("/output/" + out_name + ".out", "w") as handle:
        if answers:
            handle.write("\n".join(answers) + "\n")


if __name__ == "__main__":
    main()
