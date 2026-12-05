"""Functional-dependency theory, implemented.

Everything a textbook normalisation chapter does by hand:

* ``closure``             attribute closure X⁺                       O(|F| · |R|) per pass
* ``implies``             does F ⊨ X → Y ?
* ``minimal_cover``       canonical / minimal cover of F
* ``candidate_keys``      all candidate keys (pruned search over subsets)
* ``project``             FDs that hold on a sub-schema (projection of F⁺)
* ``is_bcnf`` / ``is_3nf`` normal-form tests with the violating FD
* ``bcnf_decompose``      lossless BCNF decomposition
* ``synthesize_3nf``      Bernstein's 3NF synthesis (lossless + dependency preserving)
* ``is_lossless``         the chase test for lossless join
* ``preserves_dependencies``

Attributes are plain strings; attribute sets are ``frozenset``s.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple

Attrs = FrozenSet[str]


def attrs(s: Iterable[str] | str) -> Attrs:
    """attrs("A B C") or attrs(["A", "B"]) -> frozenset."""
    return frozenset(s.split()) if isinstance(s, str) else frozenset(s)


@dataclass(frozen=True)
class FD:
    lhs: Attrs
    rhs: Attrs

    @staticmethod
    def parse(text: str) -> "FD":
        """FD.parse("A B -> C D")"""
        left, right = text.split("->")
        return FD(attrs(left), attrs(right))

    def __str__(self) -> str:
        return f"{', '.join(sorted(self.lhs))} → {', '.join(sorted(self.rhs))}"


def fds(*texts: str) -> List[FD]:
    return [FD.parse(t) for t in texts]


# --------------------------------------------------------------------- basics
def closure(x: Iterable[str], f: Sequence[FD]) -> Attrs:
    result = set(x)
    changed = True
    while changed:
        changed = False
        for fd in f:
            if fd.lhs <= result and not fd.rhs <= result:
                result |= fd.rhs
                changed = True
    return frozenset(result)


def implies(f: Sequence[FD], fd: FD) -> bool:
    return fd.rhs <= closure(fd.lhs, f)


def minimal_cover(f: Sequence[FD]) -> List[FD]:
    """1) singleton right-hand sides  2) remove extraneous LHS attributes
    3) remove redundant FDs."""
    # Sorted, so the result does not depend on Python's (randomised) set order.
    g = [FD(fd.lhs, frozenset([a])) for fd in f for a in sorted(fd.rhs) if a not in fd.lhs]
    # 2) left-reduce
    reduced = []
    for fd in g:
        lhs = set(fd.lhs)
        for a in sorted(fd.lhs):
            if len(lhs) > 1 and fd.rhs <= closure(lhs - {a}, g):
                lhs.discard(a)
        reduced.append(FD(frozenset(lhs), fd.rhs))
    # de-duplicate while keeping order
    seen, g = set(), []
    for fd in reduced:
        if fd not in seen:
            seen.add(fd)
            g.append(fd)
    # 3) drop FDs implied by the others
    i = 0
    while i < len(g):
        rest = g[:i] + g[i + 1:]
        if implies(rest, g[i]):
            g = rest
        else:
            i += 1
    return g


def candidate_keys(r: Iterable[str], f: Sequence[FD]) -> List[Attrs]:
    """All candidate keys of R.

    Pruning: attributes that never appear on a right-hand side must be in
    every key; attributes that appear only on right-hand sides are in none.
    Remaining attributes are added in order of increasing subset size, and
    supersets of keys already found are skipped (minimality).
    """
    r = attrs(r)
    lhs_attrs = set().union(*(fd.lhs for fd in f)) if f else set()
    rhs_attrs = set().union(*(fd.rhs for fd in f)) if f else set()
    core = r - rhs_attrs                       # must be in every key
    middle = sorted((r & lhs_attrs & rhs_attrs) - core)
    if closure(core, f) >= r:
        return [frozenset(core)]
    keys: List[Attrs] = []
    for size in range(1, len(middle) + 1):
        for combo in combinations(middle, size):
            k = frozenset(core | set(combo))
            if any(key <= k for key in keys):
                continue
            if closure(k, f) >= r:
                keys.append(k)
    return keys


def is_superkey(x: Iterable[str], r: Iterable[str], f: Sequence[FD]) -> bool:
    return closure(x, f) >= attrs(r)


def project(f: Sequence[FD], r: Iterable[str]) -> List[FD]:
    """FDs of F⁺ restricted to sub-schema R (exponential in |R|; fine for
    the small relations that appear in practice). Returned as a minimal cover."""
    r = attrs(r)
    mentioned = set().union(*(fd.lhs | fd.rhs for fd in f)) if f else set()
    if mentioned <= r:  # projecting onto a superset of every attribute: nothing to do
        return minimal_cover(f)
    out = []
    for size in range(1, len(r)):
        for combo in combinations(sorted(r), size):
            x = frozenset(combo)
            rhs = (closure(x, f) & r) - x
            if rhs:
                out.append(FD(x, rhs))
    return minimal_cover(out)


# --------------------------------------------------------------- normal forms
def bcnf_violation(r: Iterable[str], f: Sequence[FD]) -> Optional[FD]:
    r = attrs(r)
    # Fast path: a given FD whose LHS lies inside R and is not a superkey.
    for fd in f:
        if fd.lhs <= r:
            rhs = (closure(fd.lhs, f) & r) - fd.lhs
            if rhs and not is_superkey(fd.lhs, r, f):
                return FD(fd.lhs, rhs)
    # Complete check: implied FDs on R (needed after decomposition).
    for fd in project(f, r):
        if not fd.rhs <= fd.lhs and not is_superkey(fd.lhs, r, f):
            return fd
    return None


def is_bcnf(r: Iterable[str], f: Sequence[FD]) -> bool:
    return bcnf_violation(r, f) is None


def third_nf_violation(r: Iterable[str], f: Sequence[FD]) -> Optional[FD]:
    r = attrs(r)
    local = project(f, r)
    prime = set().union(*candidate_keys(r, local))
    for fd in local:
        if is_superkey(fd.lhs, r, local):
            continue
        if not fd.rhs - fd.lhs <= prime:
            return fd
    return None


def is_3nf(r: Iterable[str], f: Sequence[FD]) -> bool:
    return third_nf_violation(r, f) is None


def second_nf_violation(r: Iterable[str], f: Sequence[FD]) -> Optional[FD]:
    """A non-prime attribute depending on a PROPER subset of some key."""
    r = attrs(r)
    local = project(f, r)
    keys = candidate_keys(r, local)
    prime = set().union(*keys)
    for key in keys:
        for size in range(1, len(key)):
            for part in combinations(sorted(key), size):
                dep = (closure(part, local) & r) - prime
                if dep:
                    return FD(frozenset(part), frozenset(dep))
    return None


# ------------------------------------------------------------- decompositions
def bcnf_decompose(r: Iterable[str], f: Sequence[FD],
                   trace: Optional[List[str]] = None) -> List[Attrs]:
    """Standard algorithm: while some Ri has a violating X → Y, replace Ri by
    X⁺∩Ri and Ri − (X⁺ − X). The result is always lossless; it may lose
    dependencies (check with ``preserves_dependencies``)."""
    todo = [attrs(r)]
    done: List[Attrs] = []
    while todo:
        ri = todo.pop()
        v = bcnf_violation(ri, f)
        if v is None:
            done.append(ri)
            continue
        xplus = closure(v.lhs, f) & ri
        r1, r2 = xplus, ri - (xplus - v.lhs)
        if trace is not None:
            trace.append(f"split on {v}:  {{{', '.join(sorted(r1))}}}  +  {{{', '.join(sorted(r2))}}}")
        todo.extend([r2, r1])
    return _drop_subsumed(done)


def synthesize_3nf(r: Iterable[str], f: Sequence[FD]) -> List[Attrs]:
    """Bernstein synthesis: one relation per group of the minimal cover with
    the same LHS, plus a key relation if no relation contains a key."""
    r = attrs(r)
    cover = minimal_cover(f)
    groups: dict = {}  # dicts keep insertion order -> deterministic
    for fd in cover:
        groups.setdefault(fd.lhs, set()).update(fd.rhs)
    schemas = [frozenset(lhs | rhs) for lhs, rhs in groups.items()]
    if not any(is_superkey(s, r, f) for s in schemas):
        schemas.append(min(candidate_keys(r, f), key=lambda k: (len(k), sorted(k))))
    used = set().union(*schemas) if schemas else set()
    if r - used:  # attributes in no FD at all
        schemas.append(frozenset(r - used) | schemas[-1])
    return _drop_subsumed(schemas)


def _drop_subsumed(schemas: List[Attrs]) -> List[Attrs]:
    out: List[Attrs] = []
    for s in sorted(set(schemas), key=len, reverse=True):
        if not any(s < t for t in out):
            out.append(s)
    return out


# --------------------------------------------------------------------- checks
def is_lossless(r: Iterable[str], decomposition: Sequence[Iterable[str]], f: Sequence[FD]) -> bool:
    """The chase / tableau test."""
    cols = sorted(attrs(r))
    # tableau[i][a] = "a" (distinguished) or ("b", i) (subscripted)
    tab = [{a: ("a" if a in attrs(ri) else ("b", i)) for a in cols}
           for i, ri in enumerate(decomposition)]
    changed = True
    while changed:
        changed = False
        for fd in f:
            for i, j in combinations(range(len(tab)), 2):
                if all(tab[i][a] == tab[j][a] for a in fd.lhs):
                    for a in fd.rhs:
                        x, y = tab[i][a], tab[j][a]
                        if x == y:
                            continue
                        keep, drop = (x, y) if x == "a" or (y != "a" and x < y) else (y, x)
                        for row in tab:  # rename symbol everywhere in the column
                            if row[a] == drop:
                                row[a] = keep
                        changed = True
    return any(all(row[a] == "a" for a in cols) for row in tab)


def preserves_dependencies(f: Sequence[FD], decomposition: Sequence[Iterable[str]]) -> Tuple[bool, List[FD]]:
    """Returns (preserved?, list of FDs that are lost). Uses the standard
    polynomial algorithm (no explicit projection of F⁺)."""
    lost = []
    for fd in f:
        z = set(fd.lhs)
        changed = True
        while changed:
            changed = False
            for ri in decomposition:
                ri = attrs(ri)
                t = closure(z & ri, f) & ri
                if not t <= z:
                    z |= t
                    changed = True
        if not fd.rhs <= z:
            lost.append(fd)
    return not lost, lost


def normal_form(r: Iterable[str], f: Sequence[FD]) -> str:
    if is_bcnf(r, f):
        return "BCNF"
    if is_3nf(r, f):
        return "3NF"
    if second_nf_violation(r, f) is None:
        return "2NF"
    return "1NF"


__all__ = [
    "FD", "fds", "attrs", "closure", "implies", "minimal_cover", "candidate_keys",
    "is_superkey", "project", "bcnf_violation", "is_bcnf", "third_nf_violation", "is_3nf",
    "second_nf_violation", "bcnf_decompose", "synthesize_3nf", "is_lossless",
    "preserves_dependencies", "normal_form",
]
