"""Tests on classic textbook examples (Ullman/Widom, Silberschatz et al.)
plus randomised property tests."""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from normalization.fd import (FD, attrs, bcnf_decompose, candidate_keys, closure, fds,  # noqa: E402
                              implies, is_3nf, is_bcnf, is_lossless, minimal_cover, normal_form,
                              preserves_dependencies, second_nf_violation, synthesize_3nf)


def A(s):
    return attrs(s)


def test_closure_textbook():
    f = fds("A B -> C", "B C -> A D", "D -> E", "C F -> B")
    assert closure(A("A B"), f) == A("A B C D E")
    assert closure(A("A"), f) == A("A")


def test_candidate_keys_multiple():
    # R(A,B,C,D), AB->C, C->D, D->A : keys AB, BC, BD
    f = fds("A B -> C", "C -> D", "D -> A")
    keys = set(candidate_keys("A B C D", f))
    assert keys == {A("A B"), A("B C"), A("B D")}


def test_minimal_cover():
    # Classic: A->BC, B->C, A->B, AB->C  ==>  A->B, B->C
    f = fds("A -> B C", "B -> C", "A -> B", "A B -> C")
    cover = minimal_cover(f)
    assert set(cover) == {FD(A("A"), A("B")), FD(A("B"), A("C"))}
    for fd in f:
        assert implies(cover, fd)


def test_normal_forms():
    # Partial dependency on part of the key -> only 1NF
    assert normal_form("S C N G", fds("S -> N", "S C -> G")) == "1NF"
    # Transitive dependency -> 2NF but not 3NF
    assert normal_form("E D M", fds("E -> D", "D -> M")) == "2NF"
    # Street/City/Zip: 3NF but not BCNF
    f = fds("Street City -> Zip", "Zip -> City")
    assert is_3nf("Street City Zip", f) and not is_bcnf("Street City Zip", f)
    assert normal_form("Street City Zip", f) == "3NF"
    assert normal_form("A B", fds("A -> B")) == "BCNF"


def test_bcnf_decomposition_street_city_zip_loses_dependency():
    r, f = "Street City Zip", fds("Street City -> Zip", "Zip -> City")
    d = bcnf_decompose(r, f)
    assert all(is_bcnf(ri, f) for ri in d)
    assert is_lossless(r, d, f)
    ok, lost = preserves_dependencies(f, d)
    assert not ok and lost == [FD(A("City Street"), A("Zip"))]


def test_3nf_synthesis_preserves_everything():
    r, f = "Street City Zip", fds("Street City -> Zip", "Zip -> City")
    d = synthesize_3nf(r, f)
    assert all(is_3nf(ri, f) for ri in d)
    assert is_lossless(r, d, f)
    assert preserves_dependencies(f, d)[0]


def test_lossy_decomposition_detected():
    f = fds("A -> B")
    assert not is_lossless("A B C", [A("A B"), A("B C")], f)
    assert is_lossless("A B C", [A("A B"), A("A C")], f)


def test_second_nf_violation_reports_partial_dependency():
    v = second_nf_violation("S C N G", fds("S -> N", "S C -> G"))
    assert v == FD(A("S"), A("N"))


@pytest.mark.parametrize("seed", range(300))
def test_random_schemas_properties(seed):
    rng = random.Random(seed)
    letters = "ABCDEFG"[: rng.randint(3, 7)]
    f = []
    for _ in range(rng.randint(1, 6)):
        lhs = rng.sample(letters, rng.randint(1, 2))
        rhs = rng.sample([c for c in letters if c not in lhs], 1)
        f.append(FD(A(lhs), A(rhs)))
    r = A(list(letters))

    # minimal cover is equivalent to F
    cover = minimal_cover(f)
    assert all(implies(cover, fd) for fd in f) and all(implies(f, fd) for fd in cover)

    # every candidate key is a minimal superkey
    keys = candidate_keys(r, f)
    assert keys
    for k in keys:
        assert closure(k, f) >= r
        assert all(not closure(k - {a}, f) >= r for a in k)

    # BCNF: lossless and every part in BCNF
    d = bcnf_decompose(r, f)
    assert set().union(*d) == r
    assert all(is_bcnf(ri, f) for ri in d)
    assert is_lossless(r, d, f)

    # 3NF synthesis: lossless, dependency preserving, every part in 3NF
    d3 = synthesize_3nf(r, f)
    assert set().union(*d3) == r
    assert is_lossless(r, d3, f)
    assert preserves_dependencies(f, d3)[0]
    assert all(is_3nf(ri, f) for ri in d3)
