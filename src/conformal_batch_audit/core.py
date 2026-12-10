"""Exact count, scan, and joint inference for one prespecified audit batch."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from fractions import Fraction
from heapq import heappop, heappush
from itertools import accumulate, chain, repeat
from math import comb, factorial, gcd, isfinite
from numbers import Integral, Rational, Real
from secrets import randbelow
from types import MappingProxyType
from typing import Iterable, Iterator, Mapping, NamedTuple, Optional, Sequence, Union, overload


Probability = Union[int, float, Fraction]
Score = Union[int, float, Fraction]
_ONE = Fraction(1)
_ZERO = Fraction(0)
# Workspace budget for the exact count and window tables.
_MAX_EXACT_WORKSPACE_BYTES = 128 * 1024 ** 2
_WORKSPACE_ERROR = (
    "window state table exceeds the 128 MiB exact-workspace budget; "
    "use shorter clustering windows or a smaller batch fixed in advance"
)


def _integer(value: int, label: str) -> int:
    if not isinstance(value, Integral) or isinstance(value, bool):
        raise TypeError(f"{label} must be an integer")
    return int(value)


@dataclass(frozen=True)
class AuditPlan:
    """Fixed calibration size, one-based threshold rank, and scan geometry."""

    n_calibration: int
    rank: int
    batch_size: int
    windows: tuple[int, ...]

    def __post_init__(self) -> None:
        n = _integer(self.n_calibration, "calibration size")
        q = _integer(self.rank, "rank")
        m = _integer(self.batch_size, "batch size")
        widths = tuple(_integer(w, "window width") for w in self.windows)
        if not 1 <= q <= n:
            raise ValueError("rank must be between 1 and calibration size")
        if m < 1:
            raise ValueError("batch size must be positive")
        if not widths or any(not 1 <= w <= m for w in widths):
            raise ValueError("provide at least one window width between 1 and batch size")
        if len(set(widths)) != len(widths):
            raise ValueError("window widths must be distinct")
        object.__setattr__(self, "n_calibration", n)
        object.__setattr__(self, "rank", q)
        object.__setattr__(self, "batch_size", m)
        object.__setattr__(self, "windows", tuple(sorted(widths)))


@dataclass(frozen=True)
class AuditResult:
    """Exact p-values and the most extreme window's one-based inclusive coordinates."""

    miss_count: int
    window: tuple[int, int, int]
    p_count: Fraction
    p_scan: Fraction
    p_product: Fraction
    p_min: Fraction
    p_iid: Fraction


class ScoredBatch(NamedTuple):
    """Ordered misses, numerical cutoff, and optional tie-randomization replay code."""

    misses: tuple[int, ...]
    threshold: Score
    tie_seed: Optional[int]


class _CheckedScores(NamedTuple):
    original: tuple[Score, ...]
    keys: tuple[Score, ...]

    def cutoff(self, rank: int) -> tuple[Score, Score]:
        index = sorted(range(len(self.keys)), key=self.keys.__getitem__)[rank - 1]
        return self.original[index], self.keys[index]


def _score_key(value: Score, label: str) -> Score:
    if not isinstance(value, Real) or isinstance(value, bool):
        raise TypeError(f"{label} must contain real numbers")
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, Rational):
        return Fraction(int(value.numerator), int(value.denominator))
    if isinstance(value, float):
        # Float subclasses can promote the other operand before comparison.
        # Native Python float comparisons preserve distinctions from integers.
        value = float(value)
    else:
        as_ratio = getattr(value, "as_integer_ratio", None)
        if as_ratio is not None:
            # Extended-precision binary scalars may lose information in float().
            try:
                numerator, denominator = as_ratio()
            except (OverflowError, ValueError) as error:
                raise ValueError(f"{label} must contain finite scores") from error
            return Fraction(int(numerator), int(denominator))
    if not isfinite(value):
        raise ValueError(f"{label} must contain finite scores")
    return value


def _checked_scores(values: Iterable[Score], label: str) -> _CheckedScores:
    scores = tuple(values)
    if not scores:
        raise ValueError(f"{label} must contain at least one score")
    return _CheckedScores(scores, tuple(_score_key(value, label) for value in scores))


def _check_plan_score_lengths(plan: AuditPlan, calibration_size: int, audit_size: int) -> None:
    if calibration_size != plan.n_calibration or audit_size != plan.batch_size:
        raise ValueError(
            "score lengths must match the audit plan "
            f"(expected {plan.n_calibration} calibration and {plan.batch_size} audit scores, "
            f"received {calibration_size} calibration and {audit_size} audit scores)"
        )


def score_batch(
    calibration_scores: Iterable[Score],
    audit_scores: Iterable[Score],
    rank: Union[int, AuditPlan],
    tie_seed: Optional[int] = None,
) -> ScoredBatch:
    """Build miss indicators for the fixed calibration order statistic.

    Pass the same AuditPlan used for inference to check both score counts
    before applying its rank. An integer rank is a score-only option for
    working with a calibration sample of any size.

    Scores are ordered from low conformity penalty to high. An audit score
    larger than the cutoff is a miss. When audit scores equal the cutoff, a
    uniform random permutation orders all calibration and audit scores tied
    there. The returned code replays that permutation. A supplied code
    identifies a fixed draw, and the exact randomized-score guarantee
    averages over independently drawn codes, as well as over the scores.
    """
    calibration = _checked_scores(calibration_scores, "calibration scores")
    observed = _checked_scores(audit_scores, "audit scores").keys
    if isinstance(rank, AuditPlan):
        _check_plan_score_lengths(rank, len(calibration.keys), len(observed))
        q = rank.rank
    else:
        q = _integer(rank, "rank")
        if not 1 <= q <= len(calibration.keys):
            raise ValueError("rank must be between 1 and calibration size")
    if tie_seed is not None:
        tie_seed = _integer(tie_seed, "tie seed")
        if tie_seed < 0:
            raise ValueError("tie seed must be nonnegative")

    cutoff, cutoff_key = calibration.cutoff(q)
    misses = [int(score > cutoff_key) for score in observed]
    tied_audit = [i for i, score in enumerate(observed) if score == cutoff_key]
    if not tied_audit:
        return ScoredBatch(tuple(misses), cutoff, tie_seed)

    below = sum(score < cutoff_key for score in calibration.keys)
    tied_calibration = sum(score == cutoff_key for score in calibration.keys)
    size = tied_calibration + len(tied_audit)
    permutations = factorial(size)
    code = randbelow(permutations) if tie_seed is None else tie_seed
    # The mixed-radix swap codes enumerate permutations bijectively. A larger
    # replay code reuses its residue for the current tied group.
    remainder = code
    order = list(range(size))
    for width in range(size, 1, -1):
        remainder, j = divmod(remainder, width)
        i = width - 1
        order[i], order[j] = order[j], order[i]

    calibration_seen = 0
    threshold_position = 0
    for position, item in enumerate(order):
        if item < tied_calibration:
            calibration_seen += 1
            if calibration_seen == q - below:
                threshold_position = position
                break
    for item in order[threshold_position + 1:]:
        if item >= tied_calibration:
            misses[tied_audit[item - tied_calibration]] = 1
    return ScoredBatch(tuple(misses), cutoff, code)


def _choose(n: int, k: int) -> int:
    return comb(n, k) if 0 <= k <= n else 0


def _upper_sums(masses: Sequence[Fraction]) -> tuple[Fraction, ...]:
    return tuple(reversed(tuple(accumulate(reversed(masses)))))


def _beta_binomial_mass(n: int, q: int, m: int) -> tuple[Fraction, ...]:
    pooled = comb(n + m, n)
    return tuple(
        Fraction(comb(q - 1 + m - k, q - 1) * comb(n - q + k, n - q), pooled)
        for k in range(m + 1)
    )


def _binomial_mass(n: int, q: int, m: int) -> tuple[Fraction, ...]:
    miss = n + 1 - q
    denominator = (n + 1) ** m
    return tuple(
        Fraction(comb(m, k) * miss ** k * q ** (m - k), denominator)
        for k in range(m + 1)
    )


def _local_tails(m: int, k: int, width: int) -> tuple[Fraction, ...]:
    combinations = comb(m, width)
    mass = tuple(
        Fraction(_choose(k, j) * _choose(m - k, width - j), combinations)
        for j in range(width + 1)
    )
    return _upper_sums(mass)


@dataclass(frozen=True, eq=False)
class _WholeBatchTail(Sequence[Fraction]):
    """A local tail with all probability mass at the batch miss count."""

    size: int
    k: int

    def __len__(self) -> int:
        return self.size + 1

    @overload
    def __getitem__(self, index: int) -> Fraction: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[Fraction, ...]: ...

    def __getitem__(self, index: Union[int, slice]) -> Union[Fraction, tuple[Fraction, ...]]:
        indices = range(len(self))[index]
        if isinstance(indices, range):
            return tuple(_ONE if i <= self.k else _ZERO for i in indices)
        return _ONE if indices <= self.k else _ZERO

    def __iter__(self) -> Iterator[Fraction]:
        return chain(repeat(_ONE, self.k + 1), repeat(_ZERO, self.size - self.k))

    def __eq__(self, other: object) -> bool:
        if isinstance(other, _WholeBatchTail):
            return self.size == other.size and self.k == other.k
        if isinstance(other, tuple):
            return tuple(self) == other
        return NotImplemented

    def __hash__(self) -> int:
        return hash(tuple(self))


def _prefix_upper_bounds(m: int, steps: Sequence[tuple[int, int]]) -> Iterable[tuple[int, int]]:
    """Yield the greatest feasible prefix counts via shortest paths from zero."""
    distances = [0] + [m + 1] * m
    pending = [(0, 0)]
    while pending:
        distance, position = heappop(pending)
        if distance != distances[position]:
            continue
        yield position, distance
        for step, weight in steps:
            target = position + step
            upper = distance + weight
            if 0 <= target <= m and upper < distances[target]:
                distances[target] = upper
                heappush(pending, (upper, target))


def _maxima_are_attainable(
    m: int, k: int, widths: tuple[int, ...], maxima: tuple[int, ...]
) -> bool:
    """Test joint realizability using shortest paths on prefix counts.

    For any binary word, its complete maximum-count function F(i) increases
    by zero or one and is subadditive. Thus F(i) itself gives prefix counts
    for a word whose width-w maxima F(w) are all attained at its prefixes.
    Subadditivity ensures no other window of this word exceeds its prefix.

    It suffices to find prefix counts P with P[0] = 0, P[m] = k and
    P[w] equal to the given maximum at width w, subject to window caps
    and binary increments. The difference constraints for the upper bounds
    have nonnegative integer edge weights. Distances from zero give the
    greatest feasible prefix counts for those upper bounds. Each prescribed
    prefix already has its upper bound, so a smaller distance rules it out.
    """
    required = dict(zip(widths, maxima))
    required[m] = k
    # Each edge pos -> pos + step enforces P[pos + step] <= P[pos] + weight.
    # The step m applies only at zero and caps the total at k.
    steps = ((-1, 0), (1, 1), (m, k)) + tuple(zip(widths, maxima))
    return all(distance >= required.get(position, 0)
               for position, distance in _prefix_upper_bounds(m, steps))


def _implied_cap(width: int, shorter_or_longer: int, cap: int) -> int:
    blocks, remainder = divmod(width, shorter_or_longer)
    return blocks * cap + min(remainder, cap)


def _cap_signature(
    widths: tuple[int, ...], caps: tuple[int, ...]
) -> tuple[tuple[int, int], ...]:
    if min(caps) <= 0:
        # Every position is in at least one complete window of each width.
        return ((1, -1 if min(caps) < 0 else 0),)
    active = tuple((w, c) for w, c in zip(widths, caps) if c < w)
    return tuple(
        (w, cap)
        for w, cap in active
        if not any(w != source and _implied_cap(w, source, limit) <= cap
                   for source, limit in active)
    )


def _scan_signatures(
    widths: tuple[int, ...], local_row: Mapping[int, Sequence[Fraction]],
) -> Iterable[tuple[Fraction, tuple[tuple[int, int], ...]]]:
    levels = sorted({p for w in widths for p in local_row[w] if p > 0})
    for level in levels:
        caps = tuple(
            next((j - 1 for j, p in enumerate(local_row[w]) if p <= level), w)
            for w in widths
        )
        yield level, _cap_signature(widths, caps)


def _compress_transitions(
    transitions: tuple[tuple[int, int], ...]
) -> tuple[list[int], tuple[tuple[int, int], ...]]:
    """Group suffixes that accept exactly the same future continuations."""
    # All regular states are accepting. The rejecting sink uses index -1.
    labels = [0] * len(transitions) + [-1]
    size = 1
    while True:
        classes: dict[tuple[int, int, int], int] = {}
        representatives = []
        next_labels = []
        for state, (zero, one) in enumerate(transitions):
            signature = (labels[state], labels[zero], labels[one])
            if signature not in classes:
                classes[signature] = len(classes)
                representatives.append((zero, one))
            next_labels.append(classes[signature])
        next_labels.append(-1)
        if len(classes) == size:
            compressed = tuple((next_labels[zero], next_labels[one])
                               for zero, one in representatives)
            return next_labels[:-1], compressed
        labels = next_labels
        size = len(classes)


def _raw_state_count(history: int) -> int:
    state_limit = _MAX_EXACT_WORKSPACE_BYTES // 256
    if history >= state_limit.bit_length():
        raise ValueError(_WORKSPACE_ERROR)
    return 1 << history


def _packed_workspace_bytes(states: int, encoded_length: int) -> int:
    return 2 * states * (encoded_length + 128)


def _packed_layout(m: int, history: int, active: Sequence[tuple[int, int]]) -> tuple[int, int]:
    # Every coefficient is at most 2**m. One extra bit leaves a no-carry radix.
    coefficient_bytes = (m + 8) // 8
    degree_bound = min(_implied_cap(m, w, cap) for w, cap in active)
    return coefficient_bytes, (max(history, degree_bound) + 1) * coefficient_bytes


def _capped_automaton(
    popcount: Sequence[int], constraints: Sequence[tuple[int, int, int]],
) -> tuple[list[int], tuple[tuple[int, int], ...]]:
    mask = len(popcount) // 2 - 1
    destination = [
        (extension & mask)
        if all(popcount[extension & w_mask] <= cap for _, w_mask, cap in constraints)
        else -1
        for extension in range(len(popcount))
    ]
    return _compress_transitions(tuple(zip(destination[0::2], destination[1::2])))


def _capped_counts(m: int, signature: tuple[tuple[int, int], ...]) -> tuple[int, ...]:
    """Count length-m binary words by total under all sliding-window caps."""
    if signature == ((1, -1),):
        return (0,) * (m + 1)
    if signature == ((1, 0),):
        return (1,) + (0,) * m
    active = [(w, cap) for w, cap in signature if w < m]
    whole_cap = next((cap for w, cap in signature if w == m), m)
    if not active:
        return tuple(comb(m, k) if k <= whole_cap else 0 for k in range(m + 1))

    history = active[-1][0] - 1
    number_states = _raw_state_count(history)
    coefficient_bytes, encoded_length = _packed_layout(m, history, active)
    shift = 8 * coefficient_bytes

    popcount = [bin(word).count("1") for word in range(number_states * 2)]
    constraints = [(w, (1 << w) - 1, cap) for w, cap in active]
    # Until the longest history is full, a cap can be checked only for a
    # completed window. Each distinct suffix here is a single whole prefix.
    allowed = [0]
    for length in range(1, history + 1):
        eligible = [(w_mask, cap) for w, w_mask, cap in constraints if w <= length]
        allowed = [
            extension
            for prefix in allowed
            for extension in ((prefix << 1), (prefix << 1) | 1)
            if all(popcount[extension & w_mask] <= cap for w_mask, cap in eligible)
        ]

    # Once a full suffix exists, the same transitions apply at each position.
    labels, transitions = _capped_automaton(popcount, constraints)
    if _packed_workspace_bytes(len(transitions), encoded_length) > _MAX_EXACT_WORKSPACE_BYTES:
        raise ValueError(_WORKSPACE_ERROR)
    generation = [0] * len(transitions)
    for prefix in allowed:
        generation[labels[prefix]] += 1 << (popcount[prefix] * shift)
    for _ in range(history, m):
        following = [0] * len(transitions)
        for state_value, (zero_dest, one_dest) in zip(generation, transitions):
            if state_value:
                if zero_dest >= 0:
                    following[zero_dest] += state_value
                if one_dest >= 0:
                    following[one_dest] += state_value << shift
        generation = following

    encoded = sum(generation).to_bytes(encoded_length, byteorder="little")
    return tuple(
        int.from_bytes(encoded[k * coefficient_bytes:(k + 1) * coefficient_bytes], "little")
        if k <= whole_cap else 0
        for k in range(m + 1)
    )


def _maximum_capped_count(m: int, signature: tuple[tuple[int, int], ...]) -> int:
    if not signature:
        return m
    if len(signature) == 1:
        width, cap = signature[0]
        # Repeating a width-length block with the ones first attains this bound.
        return -1 if cap < 0 else _implied_cap(m, width, cap)
    steps = ((-1, 0), (1, 1)) + signature
    return next(count for position, count in _prefix_upper_bounds(m, steps) if position == m)


def preflight_plan(plan: AuditPlan) -> None:
    """Check exact table workspace before allocating inference tables."""
    if not isinstance(plan, AuditPlan):
        raise TypeError("plan must be an AuditPlan")
    m = plan.batch_size
    total = plan.n_calibration + 1
    iid_base = total // gcd(total, plan.rank)
    # The reduced binomial mass denominators retain at least this many bits.
    # Each prime exponent in C(m, k) is at most floor(log2(m)), by counting
    # carries in that prime base. The probability numerators are coprime to iid_base.
    mass_bits = (m - (m.bit_length() - 1)) * (iid_base.bit_length() - 1)
    # Subtracting adjacent tails gives a mass. The two tail denominators
    # together must store at least as many bits as that mass denominator.
    if (m // 2) * mass_bits > 8 * _MAX_EXACT_WORKSPACE_BYTES:
        raise ValueError(
            f"exact count tables for {m:,} batch rows exceed the 128 MiB exact-workspace budget; "
            "use a smaller batch fixed in advance"
        )
    widths = tuple(w for w in plan.windows if w < m)
    width = max(widths, default=1)
    if width == 1:
        return
    # With k equal to the longest proper width, its all-miss window gives
    # the unique smallest local tail. Its (width - 1) cap must be processed.
    raw_states = _raw_state_count(width - 1)
    if _packed_workspace_bytes(raw_states, (m + 1) * ((m + 8) // 8)) <= _MAX_EXACT_WORKSPACE_BYTES:
        return

    capacities: dict[tuple[tuple[int, int], ...], int] = {}
    for k in range(m + 1):
        local_row = {w: _local_tails(m, k, w) for w in widths}
        for _, signature in _scan_signatures(widths, local_row):
            if signature not in capacities:
                active = [(w, cap) for w, cap in signature if 0 < cap and w < m]
                if active:
                    history = active[-1][0] - 1
                    states = _raw_state_count(history)
                    _, encoded_length = _packed_layout(m, history, active)
                    if _packed_workspace_bytes(states, encoded_length) > _MAX_EXACT_WORKSPACE_BYTES:
                        popcount = [bin(word).count("1") for word in range(states * 2)]
                        constraints = [(w, (1 << w) - 1, cap) for w, cap in active]
                        _, transitions = _capped_automaton(popcount, constraints)
                        if _packed_workspace_bytes(len(transitions), encoded_length) > _MAX_EXACT_WORKSPACE_BYTES:
                            raise ValueError(_WORKSPACE_ERROR)
                capacities[signature] = _maximum_capped_count(m, signature)
            # Caps are upper bounds. Deleting ones preserves feasibility, so
            # the null-table loop stops at exactly this first impossible total.
            if k > capacities[signature]:
                break


def _cdf(masses: Mapping[Fraction, Fraction]) -> dict[Fraction, Fraction]:
    result = {}
    total = _ZERO
    for value, mass in sorted(masses.items()):
        total += mass
        result[value] = total
    return result


def _probability(value: Probability) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError("alpha must be a real probability")
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError("alpha must be finite")
        # Use decimal input semantics at common thresholds such as 0.05.
        p = Fraction(str(value))
    else:
        # Normalize foreign integral and rational terms to Python integers and
        # preserve the exact ratio of non-native binary floating-point types.
        try:
            p = Fraction(_score_key(value, "alpha"))
        except ValueError as error:
            raise ValueError("alpha must be finite") from error
    if not 0 <= p <= 1:
        raise ValueError("alpha must be between 0 and 1")
    return p


class ExactAudit:
    """Precompute and reuse all null distributions for an audit design.

    The beta-binomial upper tail tests excess misses. The scan tail conditions
    on total misses and accounts for overlapping windows. Product and minimum
    combine those two component p-values and are each recalibrated over the
    same discrete joint null. The i.i.d. binomial tail is a comparison.
    Inspect the null tables through read-only properties.
    """

    def __init__(self, plan: AuditPlan):
        preflight_plan(plan)
        self._plan = plan
        n, q, m, widths = plan.n_calibration, plan.rank, plan.batch_size, plan.windows
        # Given K=k, the full-batch window contains exactly k misses and
        # contributes the constant local tail one. A shorter window wins any tie.
        self._scan_widths = tuple(w for w in widths if w < m)
        self._count_mass = _beta_binomial_mass(n, q, m)
        self._count_tails = _upper_sums(self._count_mass)
        self._iid_tails = _upper_sums(_binomial_mass(n, q, m))
        self._local_tails: tuple[Mapping[int, Sequence[Fraction]], ...] = tuple(
            MappingProxyType({w: _WholeBatchTail(m, k) if w == m else _local_tails(m, k, w)
                              for w in widths})
            for k in range(m + 1)
        )
        if not self._scan_widths:
            self._scan_tails = (MappingProxyType({_ONE: _ONE}),) * (m + 1)
            count_cdf = MappingProxyType({tail: tail for tail in reversed(self._count_tails)})
            self._joint_tails = MappingProxyType({"product": count_cdf, "min": count_cdf})
            return

        conditional = []
        products: dict[Fraction, Fraction] = defaultdict(Fraction)
        minima: dict[Fraction, Fraction] = defaultdict(Fraction)
        caps_cache: dict[tuple[tuple[int, int], ...], tuple[int, ...]] = {}
        for k, local_row in enumerate(self._local_tails):
            available = comb(m, k)
            previous = available
            row = {}
            count_p = self._count_tails[k]
            for level, signature in _scan_signatures(self._scan_widths, local_row):
                if signature not in caps_cache:
                    caps_cache[signature] = _capped_counts(m, signature)
                survivors = caps_cache[signature][k]
                if survivors < previous:
                    scan_p = Fraction(available - survivors, available)
                    row[level] = scan_p
                    mass = self._count_mass[k] * Fraction(previous - survivors, available)
                    products[count_p * scan_p] += mass
                    minima[min(count_p, scan_p)] += mass
                previous = survivors
                if survivors == 0:
                    break
            if previous != 0:
                raise ArithmeticError("scan support did not exhaust the conditional mass")
            conditional.append(MappingProxyType(row))
        self._scan_tails = tuple(conditional)
        self._joint_tails = MappingProxyType({
            "product": MappingProxyType(_cdf(products)), "min": MappingProxyType(_cdf(minima)),
        })
        if any(next(reversed(row.values())) != _ONE for row in self._joint_tails.values()):
            raise ArithmeticError("joint null mass did not sum to one")

    @property
    def plan(self) -> AuditPlan:
        """The immutable design used to build this instance's tables."""
        return self._plan

    @property
    def count_mass(self) -> tuple[Fraction, ...]:
        return self._count_mass

    @property
    def count_tails(self) -> tuple[Fraction, ...]:
        return self._count_tails

    @property
    def iid_tails(self) -> tuple[Fraction, ...]:
        return self._iid_tails

    @property
    def local_tails(self) -> tuple[Mapping[int, Sequence[Fraction]], ...]:
        return self._local_tails

    @property
    def scan_tails(self) -> tuple[Mapping[Fraction, Fraction], ...]:
        return self._scan_tails

    @property
    def joint_tails(self) -> Mapping[str, Mapping[Fraction, Fraction]]:
        return self._joint_tails

    def _pvalues(self, k: int, raw: Fraction) -> dict[str, Fraction]:
        count = self._count_tails[k]
        scan = self._scan_tails[k][raw]
        return {
            "count": count,
            "scan": scan,
            "product": self._joint_tails["product"][count * scan],
            "min": self._joint_tails["min"][min(count, scan)],
            "iid": self._iid_tails[k],
        }

    def evaluate(self, misses: Iterable[int]) -> AuditResult:
        """Evaluate one ordered batch. Window ties use shorter, then leftmost."""
        bits = tuple(misses)
        m = self.plan.batch_size
        if len(bits) != m:
            raise ValueError(f"expected {m} miss indicators; received {len(bits)}")
        if any(not isinstance(b, Integral) or b not in (0, 1) for b in bits):
            raise ValueError("miss indicators must be binary integers (0 or 1)")
        prefix = tuple(accumulate((int(b) for b in bits), initial=0))
        k = prefix[-1]
        row = self.local_tails[k]
        # Any proper-width window has a tail at most one and wins ties.
        best = (_ONE, m, 0, k)
        for width in self._scan_widths:
            tails = row[width]
            for start in range(m - width + 1):
                observed = prefix[start + width] - prefix[start]
                candidate = (tails[observed], width, start, observed)
                if candidate < best:
                    best = candidate
        raw, width, start, observed = best
        p = self._pvalues(k, raw)
        return AuditResult(k, (start + 1, start + width, observed), p["count"],
                           p["scan"], p["product"], p["min"], p["iid"])

    def pvalues_for_maxima(self, miss_count: int, maxima: Sequence[int]) -> dict[str, Fraction]:
        """Evaluate jointly attainable maximum counts in canonical window order.

        Raises ValueError if no binary batch has the specified total and all
        the given per-width maxima, even if its raw scan tail occurs for some
        other feasible profile.
        """
        k = _integer(miss_count, "miss count")
        m = self.plan.batch_size
        widths = self.plan.windows
        if not 0 <= k <= m:
            raise ValueError("miss count must be between 0 and batch size")
        if len(maxima) != len(widths):
            raise ValueError("provide one maximum count per window width")
        counts = tuple(_integer(value, "window maximum") for value in maxima)
        for w, value in zip(widths, counts):
            if not max(0, k - (m - w)) <= value <= min(w, k):
                raise ValueError("window maximum is inconsistent with batch miss count")
        scan_widths = self._scan_widths
        if scan_widths and not _maxima_are_attainable(m, k, scan_widths, counts[:len(scan_widths)]):
            raise ValueError("window maxima are not jointly attainable for this batch miss count")
        return self._pvalues_for_attainable_maxima(k, counts)

    def _pvalues_for_attainable_maxima(self, k: int, maxima: Sequence[int]) -> dict[str, Fraction]:
        """Fast lookup when maxima were obtained from an actual binary word."""
        raw = min((self.local_tails[k][w][value] for w, value in zip(self._scan_widths, maxima)),
                  default=_ONE)
        return self._pvalues(k, raw)

    def null_size(self, method: str = "product", alpha: Probability = Fraction(1, 20)) -> Fraction:
        """Return the attained probability of reporting p <= alpha under the audit null."""
        threshold = _probability(alpha)
        if method == "count":
            return max((p for p in self.count_tails if p <= threshold), default=_ZERO)
        if method == "scan":
            return sum(
                (mass * max((p for p in row.values() if p <= threshold), default=_ZERO)
                 for mass, row in zip(self.count_mass, self.scan_tails)),
                _ZERO,
            )
        if method == "iid":
            return sum(
                (mass for mass, p in zip(self.count_mass, self.iid_tails) if p <= threshold),
                _ZERO,
            )
        if method not in self.joint_tails:
            raise ValueError(f"unknown method: {method}")
        support = self.joint_tails[method].values()
        return max((p for p in support if p <= threshold), default=_ZERO)

    def boundary(
        self,
        method: str,
        alpha: Probability,
        miss_count: Optional[int] = None,
    ) -> tuple[Fraction, Fraction]:
        """Return a critical p-value and probability of rejecting at equality.

        Rejection below the boundary is automatic. Rejection at equality uses
        independent auxiliary randomness. The scan boundary is conditional
        on total misses, and the other calibrated boundaries are marginal.
        """
        threshold = _probability(alpha)
        if method == "scan":
            if miss_count is None:
                raise ValueError("scan boundary requires miss count")
            k = _integer(miss_count, "miss count")
            if not 0 <= k <= self.plan.batch_size:
                raise ValueError("miss count must be between 0 and batch size")
            support: Iterable[Fraction] = self.scan_tails[k].values()
        elif method == "count":
            support = reversed(self.count_tails)
        elif method in self.joint_tails:
            support = self.joint_tails[method].values()
        else:
            raise ValueError(f"exact-size boundary is unavailable for {method}")
        previous = _ZERO
        for p in support:
            if p >= threshold:
                return p, (threshold - previous) / (p - previous)
            previous = p
        raise ArithmeticError("null support did not reach one")

    def export_tables(self, *, include_local_tails: bool = True) -> dict:
        """Return JSON-ready tables with exact rational strings for keys and values.

        Ordinary rationals use decimal integers. Large numerators or denominators
        use `0x`-prefixed hexadecimal integers. Parse each component with
        `int(component, 0)` and use denominator one for a string without a slash.
        Set `include_local_tails=False` to omit the dense local tail table.
        """
        from ._rational import encode_rational

        def rational(value: Fraction) -> str:
            return encode_rational(value)[0]

        def strings(row: Mapping[Fraction, Fraction]) -> dict[str, str]:
            return {rational(key): rational(value) for key, value in row.items()}

        design = asdict(self.plan)
        design["windows"] = list(self.plan.windows)
        m = self.plan.batch_size
        local = {}
        if include_local_tails:
            local["local_tails"] = [
                {str(w): ["1"] * (k + 1) + ["0"] * (m - k) if w == m
                 else [rational(p) for p in tails] for w, tails in row.items()}
                for k, row in enumerate(self.local_tails)
            ]
        return {
            "plan": design,
            "count_tails": [rational(p) for p in self.count_tails],
            "iid_tails": [rational(p) for p in self.iid_tails],
            **local,
            "scan_tails": [strings(row) for row in self.scan_tails],
            "joint_tails": {name: strings(row) for name, row in self.joint_tails.items()},
        }
