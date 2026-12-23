"""Deterministic AST mutations for C004, using only the standard library ``ast`` module.

A *site* is one place where one operator can be applied. Sites are enumerated in ``ast.walk``
order, which is deterministic for a given source, so a site can be re-applied to a fresh parse.
Code inside ``if __name__ == "__main__":`` blocks is never mutated.

Trivial compiler equivalence (TCE, D-065): a mutant whose compiled bytecode is identical to the
gold's (for example when CPython folds both versions to the same constant) is provably equivalent
and is never selected.
"""

from __future__ import annotations

import ast
import random
import types
from dataclasses import dataclass

from aethens.checks.sources import UNPARSABLE, parse_python

_BOUNDARY: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
}
_NEGATE: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Lt: ast.GtE,
    ast.LtE: ast.Gt,
    ast.Gt: ast.LtE,
    ast.GtE: ast.Lt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}
_BINOP: dict[type[ast.operator], type[ast.operator]] = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.Div,
    ast.Div: ast.Mult,
    ast.FloorDiv: ast.Mult,
    ast.Mod: ast.FloorDiv,
    ast.Pow: ast.Mult,
}
_SYMBOL: dict[type[ast.AST], str] = {
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.In: "in",
    ast.NotIn: "not in",
    ast.Is: "is",
    ast.IsNot: "is not",
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
    ast.FloorDiv: "//",
    ast.Mod: "%",
    ast.Pow: "**",
    ast.And: "and",
    ast.Or: "or",
}


# A mutant that compiles to the bytecode of the gold is thrown away, but costs as much as any other.
# Real golds almost never have one; a large file of dead code kept select_mutants busy for a day.
TRIES_PER_MUTANT = 10
# Every try parses, prints and compiles a whole file, so the tries for a large one are limited by
# its size too. A count and not a time, so that every machine selects the same mutants.
MAX_WORK_CHARS = 10_000_000
_MAX_INT_BITS = 4096  # str() refuses integers of more than 4300 digits


@dataclass(frozen=True)
class Site:
    index: int  # position in ast.walk order
    operator: str
    sub: int  # comparator position for Compare nodes, else 0
    line: int
    description: str


@dataclass(frozen=True)
class Mutant:
    file: str
    site: Site
    source: str

    @property
    def key(self) -> str:
        return f"{self.file}:{self.site.index}:{self.site.operator}:{self.site.sub}"


def _is_main_guard(node: ast.AST) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    t = node.test
    return (
        isinstance(t.left, ast.Name)
        and t.left.id == "__name__"
        and len(t.comparators) == 1
        and isinstance(t.comparators[0], ast.Constant)
        and t.comparators[0].value == "__main__"
    )


def _skipped(tree: ast.AST) -> set[int]:
    skip: set[int] = set()
    for node in ast.walk(tree):
        # ast.walk is breadth-first, so an outer guard has already covered the ones inside it.
        if id(node) not in skip and _is_main_guard(node):
            skip.update(id(n) for n in ast.walk(node))
    return skip


def _sites_for(index: int, node: ast.AST) -> list[Site]:
    line = getattr(node, "lineno", 0)
    out: list[Site] = []
    if isinstance(node, ast.Compare):
        for j, op in enumerate(node.ops):
            sym = _SYMBOL[type(op)]
            if type(op) in _BOUNDARY:
                new = _SYMBOL[_BOUNDARY[type(op)]]
                out.append(Site(index, "compare-boundary", j, line, f"'{sym}' -> '{new}'"))
            if type(op) in _NEGATE:
                new = _SYMBOL[_NEGATE[type(op)]]
                out.append(Site(index, "compare-negate", j, line, f"'{sym}' -> '{new}'"))
    elif isinstance(node, ast.BinOp) and type(node.op) in _BINOP:
        a, b = _SYMBOL[type(node.op)], _SYMBOL[_BINOP[type(node.op)]]
        out.append(Site(index, "binop-swap", 0, line, f"'{a}' -> '{b}'"))
    elif isinstance(node, ast.AugAssign) and type(node.op) in _BINOP:
        a, b = _SYMBOL[type(node.op)], _SYMBOL[_BINOP[type(node.op)]]
        out.append(Site(index, "augassign-swap", 0, line, f"'{a}=' -> '{b}='"))
    elif (
        isinstance(node, ast.Constant)
        and isinstance(node.value, int)
        and not isinstance(node.value, bool)
        and node.value.bit_length() <= _MAX_INT_BITS
    ):
        v = node.value
        out.append(Site(index, "constant-plus-one", 0, line, f"constant {v} -> {v + 1}"))
    elif isinstance(node, ast.If | ast.While | ast.IfExp):
        out.append(Site(index, "negate-condition", 0, line, "condition negated"))
    elif isinstance(node, ast.Return) and node.value is not None:
        if not (isinstance(node.value, ast.Constant) and node.value.value is None):
            out.append(Site(index, "return-none", 0, line, "return value replaced by None"))
    elif isinstance(node, ast.BoolOp):
        a = _SYMBOL[type(node.op)]
        b = "or" if a == "and" else "and"
        out.append(Site(index, "boolop-swap", 0, line, f"'{a}' -> '{b}'"))
    return out


def enumerate_sites(source: str) -> list[Site]:
    """All mutation sites in ``source``. Raises one of ``UNPARSABLE`` for unparsable code."""
    tree = parse_python(source)
    skip = _skipped(tree)
    sites: list[Site] = []
    for i, node in enumerate(ast.walk(tree)):
        if id(node) not in skip:
            sites.extend(_sites_for(i, node))
    return sites


def make_mutant(source: str, site: Site, file: str = "") -> Mutant:
    tree = parse_python(source)
    node = list(ast.walk(tree))[site.index]
    if site.operator == "compare-boundary":
        assert isinstance(node, ast.Compare)
        node.ops[site.sub] = _BOUNDARY[type(node.ops[site.sub])]()
    elif site.operator == "compare-negate":
        assert isinstance(node, ast.Compare)
        node.ops[site.sub] = _NEGATE[type(node.ops[site.sub])]()
    elif site.operator in ("binop-swap", "augassign-swap"):
        assert isinstance(node, ast.BinOp | ast.AugAssign)
        node.op = _BINOP[type(node.op)]()
    elif site.operator == "constant-plus-one":
        assert isinstance(node, ast.Constant) and isinstance(node.value, int)
        node.value = node.value + 1
    elif site.operator == "negate-condition":
        assert isinstance(node, ast.If | ast.While | ast.IfExp)
        node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
    elif site.operator == "return-none":
        assert isinstance(node, ast.Return)
        node.value = ast.Constant(value=None)
    elif site.operator == "boolop-swap":
        assert isinstance(node, ast.BoolOp)
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    else:  # pragma: no cover - sites only carry known operators
        raise ValueError(site.operator)
    ast.fix_missing_locations(tree)
    return Mutant(file=file, site=site, source=ast.unparse(tree))


def _code_key(code: types.CodeType) -> tuple[object, ...]:
    consts = tuple(
        _code_key(c) if isinstance(c, types.CodeType) else (type(c).__name__, repr(c))
        for c in code.co_consts
    )
    return (code.co_code, consts, code.co_names, code.co_varnames, code.co_freevars)


def _bytecode(source: str) -> tuple[object, ...]:
    return _code_key(compile(source, "<gold>", "exec", dont_inherit=True, optimize=0))


def bytecode_equivalent(original: str, mutant: str) -> bool:
    """True when both sources compile to the same bytecode (line and column data ignored)."""
    try:
        return _bytecode(original) == _bytecode(mutant)
    except UNPARSABLE:
        return False


@dataclass(frozen=True)
class Selection:
    mutants: list[Mutant]
    # Files left out: too large, not parsable, or impossible to print or compile again.
    unusable: tuple[str, ...] = ()
    exhausted: bool = False  # a limit on the tries ended the search


def select_mutants(files: dict[str, str], *, seed: int, salt: str, cap: int) -> list[Mutant]:
    """Seeded, capped selection of mutants over several files. Unparsable files are skipped."""
    return search_mutants(files, seed=seed, salt=salt, cap=cap).mutants


def search_mutants(files: dict[str, str], *, seed: int, salt: str, cap: int) -> Selection:
    """Like ``select_mutants``, and says what was left out.

    There are at most ``TRIES_PER_MUTANT`` tries for each mutant asked for, and they process at
    most ``MAX_WORK_CHARS`` of source.
    """
    pool: list[tuple[str, Site]] = []
    unusable: set[str] = set()
    gold: dict[str, tuple[object, ...]] = {}
    for name in sorted(files):
        try:
            sites = enumerate_sites(files[name])
            gold[name] = _bytecode(files[name])
        except UNPARSABLE:
            unusable.add(name)
            continue
        pool.extend((name, site) for site in sites)
    rng = random.Random(f"{seed}|{salt}|C004")  # noqa: S311 - selection, not security
    rng.shuffle(pool)
    chosen: list[Mutant] = []
    seen: set[str] = set()
    tries = work = 0
    for name, site in pool:
        if len(chosen) >= cap:
            break
        if name in unusable:
            continue
        tries += 1
        work += len(files[name])
        if tries > cap * TRIES_PER_MUTANT or work > MAX_WORK_CHARS:
            return Selection(chosen, tuple(sorted(unusable)), exhausted=True)
        try:
            m = make_mutant(files[name], site, name)
            if m.source in seen:
                continue
            seen.add(m.source)
            equivalent = _bytecode(m.source) == gold[name]
        except UNPARSABLE:  # printing or compiling can need a deeper stack than parsing
            unusable.add(name)
            continue
        if not equivalent:
            chosen.append(m)
    return Selection(chosen, tuple(sorted(unusable)))
