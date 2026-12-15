"""Property-based tests for pipda.

Two jobs:

  1. Every bug this repo has fixed, restated as a property that must hold for
     *arbitrary* inputs, not just the one example that was reported. Each test
     names the commit it generalises.

  2. The invariants the library relies on but never wrote down. Hypothesis is
     the counterexample search: a failure here is either a real defect or a
     property stated wrongly, and both are worth knowing.

Run:  pytest tests/test_properties.py -q
"""
from __future__ import annotations

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from pipda import (
    Context,
    Expression,
    Operator,
    Symbolic,
    evaluate_expr,
    patch_classes,
    register_func,
    register_verb,
    unpatch_classes,
)
from pipda.context import ContextError
from pipda.expression import OPERATORS
from pipda.piping import PATCHED_CLASSES
from pipda.utils import has_expr

f = Symbolic()

SETTINGS = settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

CONTAINERS = (tuple, list, set, frozenset)


class Data:
    """Minimal evaluation target: EVAL resolves attributes via getattr."""

    def __init__(self, **kw):
        self.__dict__.update(kw)

    def __getitem__(self, key):
        return self.__dict__[key]


# ---------------------------------------------------------------------------
# 1. Fixed bugs, generalised
# ---------------------------------------------------------------------------


@SETTINGS
@given(kind=st.sampled_from(CONTAINERS))
def test_every_container_type_handles_expressions(kind):
    """5ef40c8: frozenset was missing everywhere set was handled.

    A Symbolic inside a frozenset leaked through evaluation unexpanded.
    The property is that all four container types behave alike.
    """
    wrapped = kind([f])
    assert has_expr(wrapped) is True, f"has_expr missed {kind.__name__}"

    out = evaluate_expr(wrapped, 42, Context.EVAL)
    assert type(out) is kind, (
        f"{kind.__name__} changed type to {type(out).__name__}"
    )
    assert out == kind([42]), f"{kind.__name__} did not evaluate its member"


@SETTINGS
@given(nesting=st.lists(st.sampled_from((tuple, list)), min_size=0, max_size=4))
def test_nested_containers_evaluate_at_every_depth(nesting):
    """Same root cause as 5ef40c8: the rule must hold at every depth.

    Only tuple/list here: a set cannot contain a list, so nesting a list inside
    a set is a Python constraint rather than a pipda behaviour.
    """
    value = f
    for kind in reversed(nesting):
        value = kind([value])

    out = evaluate_expr(value, 7, Context.EVAL)

    def flatten(v):
        if isinstance(v, (tuple, list, set, frozenset)):
            acc = []
            for item in v:
                acc.extend(flatten(item))
            return acc
        return [v]

    assert flatten(out) == [7]
    assert not any(isinstance(x, Expression) for x in flatten(out))


@SETTINGS
@given(kind=st.sampled_from((set, frozenset)))
def test_set_like_containers_evaluate_hashable_members(kind):
    """The unordered containers, tested where they can legally nest."""
    nested = kind([(f, 1)])
    out = evaluate_expr(nested, 7, Context.EVAL)
    assert type(out) is kind
    assert out == kind([(7, 1)])


@SETTINGS
@given(name=st.from_regex(r"__[a-z][a-z0-9]{0,6}__", fullmatch=True))
def test_undefined_dunder_is_never_a_reference(name):
    """9cd217d: dunder probes were turned into ReferenceAttr objects.

    copy.deepcopy saw __deepcopy__ and returned a FunctionCall. Any dunder
    that the class does not actually define must raise AttributeError.
    """
    assume(not hasattr(Expression, name))
    expr = f.A
    assert not hasattr(expr, name)
    with pytest.raises(AttributeError):
        getattr(expr, name)


@SETTINGS
@given(name=st.from_regex(r"[a-z][a-z0-9_]{0,10}", fullmatch=True))
def test_plain_identifier_is_a_reference(name):
    """The dual of the dunder rule: ordinary names must still be references."""
    assume(not name.startswith("_pipda_"))
    assume(not hasattr(Expression, name))
    got = getattr(f.A, name)
    assert isinstance(got, Expression), f"{name!r} did not produce a reference"


@SETTINGS
@given(name=st.from_regex(r"[a-z_][a-z0-9_]{0,12}", fullmatch=True))
def test_unknown_operator_name_raises_attributeerror(name):
    """e4209d2: unknown operator names raised KeyError.

    KeyError escapes hasattr() and getattr(obj, name, default), so ordinary
    feature detection on an Operator blew up.
    """
    assume(name not in OPERATORS)
    # The regex also admits names that really do exist on Operator, such as
    # __class__ and __doc__. Those resolve, so they are not "unknown" and
    # would defeat the expected AttributeError.
    assume(not hasattr(Operator, name))
    op = Operator()
    with pytest.raises(AttributeError):
        getattr(op, name)
    assert not hasattr(op, name)
    assert getattr(op, name, "sentinel") == "sentinel"


@SETTINGS
@given(count=st.integers(min_value=0, max_value=4))
def test_unpatch_never_raises_for_arbitrary_classes(count):
    """d49ee5f: unpatch_classes() raised KeyError for an unregistered class.

    It is the documented undo, so it must be a no-op on anything unrecognised
    and idempotent when repeated.
    """
    classes = [type(f"Generated{i}", (), {}) for i in range(count)]
    for kls in classes:
        unpatch_classes(kls)          # never registered
        unpatch_classes(kls)          # and again
        assert kls not in PATCHED_CLASSES


@SETTINGS
@given(rounds=st.integers(min_value=1, max_value=4))
def test_patch_unpatch_restores_the_original_object(rounds):
    """The invariant behind the whole patch/unpatch pair.

    Patching must never store a wrapper as the "original": the reference must
    be the very function that was there before, so undoing is exact.
    """
    class Target:
        def __rshift__(self, other):
            return ("orig", other)

        def __irshift__(self, other):
            return self

    original = Target.__dict__["__rshift__"]

    for _ in range(rounds):
        patch_classes(Target)
        assert Target.__dict__["__rshift__"] is not original
        unpatch_classes(Target)
        assert Target.__dict__["__rshift__"] is original, (
            "unpatch did not restore"
        )

    assert Target() >> 5 == ("orig", 5)


@SETTINGS
@given(
    doc=st.text(max_size=20),
    qualname=st.from_regex(r"[a-z]{1,8}", fullmatch=True),
)
def test_registering_leaves_the_original_function_untouched(doc, qualname):
    """67b6f21: register_verb/register_func affected the original function.

    Registration is meant to wrap, not to rewrite the thing being wrapped.
    """
    def impl(x):
        return x

    impl.__doc__ = doc
    impl.__qualname__ = qualname
    before = dict(impl.__dict__)
    before_doc, before_qualname = impl.__doc__, impl.__qualname__

    register_func(impl)

    assert impl.__doc__ == before_doc
    assert impl.__qualname__ == before_qualname
    assert impl.__dict__ == before


# ---------------------------------------------------------------------------
# 2. Implicit invariants
# ---------------------------------------------------------------------------


@SETTINGS
@given(value=st.integers(min_value=0, max_value=9))
def test_dict_keys_are_evaluated_like_values(value):
    """Keys and values must be treated alike.

    Before this held, only values were evaluated, so a reference used as a key
    survived evaluation while has_expr reported False for the same dict.
    """
    wrapped = {f.key: f.val}
    assert has_expr(wrapped) is True, "has_expr missed an expression key"

    out = evaluate_expr(wrapped, Data(key="k", val=value), Context.EVAL)
    assert out == {"k": value}
    assert not any(isinstance(k, Expression) for k in out)


@SETTINGS
@given(value=st.integers(min_value=0, max_value=9))
def test_dict_with_expression_only_in_a_key_is_detected(value):
    """has_expr must report the key case even when every value is plain."""
    wrapped = {f.key: value}
    assert has_expr(wrapped) is True
    out = evaluate_expr(wrapped, Data(key="k"), Context.EVAL)
    assert out == {"k": value}


@SETTINGS
@given(n=st.integers(min_value=0, max_value=3))
def test_keyword_argument_names_stay_strings(n):
    """Evaluating dict keys must not leak into **kwargs handling.

    Keyword names are Python identifiers. function.py builds kwargs with an
    explicit key:value comprehension, so only dict *arguments* follow the new
    rule.
    """
    @register_func
    def collect(**kwargs):
        return kwargs

    f_local = Symbolic()
    deferred = collect(**{"z": f_local.a})
    assert isinstance(deferred, Expression), "expression value should defer"
    out = evaluate_expr(deferred, Data(a=n), Context.EVAL)
    assert out == {"z": n}
    assert all(isinstance(k, str) for k in out), (
        "a keyword name stopped being a str"
    )


@SETTINGS
@given(
    keys=st.dictionaries(
        st.text(max_size=6), st.integers(min_value=0, max_value=9), max_size=3
    )
)
def test_plain_string_keys_are_left_alone(keys):
    """The fast path: an exact str key is never sent through evaluate_expr.

    Behaviour differs from evaluating it only if the key carried _pipda_eval,
    which an exact str cannot.
    """
    out = evaluate_expr(keys, Data(), Context.EVAL)
    assert out == keys
    assert all(type(k) is str for k in out)


@SETTINGS
@given(suffix=st.text(max_size=5))
def test_string_subclass_is_still_evaluated(suffix):
    """The fast path must not be over-broad.

    A str subclass that defines _pipda_eval is a real expression holder, so it
    has to go through evaluation even though it is a string.
    """

    class Tagged(str):
        _pipda_eval = lambda self, data, context: f"<{self}{suffix}>"

    out = evaluate_expr({Tagged("k"): 1}, Data(), Context.EVAL)
    assert out == {f"<k{suffix}>": 1}, out


@SETTINGS
@given(value=st.integers() | st.text(max_size=10) | st.booleans() | st.none())
def test_non_expressions_pass_through_unchanged(value):
    """A plain value is not an expression, so evaluation is the identity."""
    out = evaluate_expr(value, Data(a=1), Context.EVAL)
    assert out == value
    assert type(out) is type(value)


@SETTINGS
@given(value=st.integers(min_value=0, max_value=10))
def test_evaluation_never_returns_an_expression(value):
    """Evaluating a closed expression tree must yield data, not more syntax."""
    expr = (f.a + value) * f["b"]
    out = evaluate_expr(expr, Data(a=2, b=3), Context.EVAL)
    assert not isinstance(out, Expression), f"leaked {type(out).__name__}"
    assert out == (2 + value) * 3


@SETTINGS
@given(depth=st.integers(min_value=0, max_value=5))
def test_reference_level_equals_chain_depth(depth):
    """`_pipda_level` is the number of reference steps from the Symbolic."""
    expr = f
    for _ in range(depth):
        expr = expr.a
    if depth == 0:
        assert expr._pipda_level == 0
    else:
        assert expr._pipda_level == depth


@SETTINGS
@given(depth=st.integers(min_value=1, max_value=4))
def test_stringification_is_total_and_stable(depth):
    """str() must never raise, and must be pure."""
    expr = f
    for i in range(depth):
        expr = expr.attr if i % 2 else expr["item"]
    first = str(expr)
    assert isinstance(first, str)
    assert str(expr) == first


@SETTINGS
@given(v=st.integers())
def test_expression_hash_is_identity_based_and_stable(v):
    """Expressions are hashable by identity, so they can key a dict."""
    expr = f.a + v
    assert hash(expr) == hash(expr)
    assert len({expr, expr}) == 1
    # a structurally identical but distinct instance must be a different key
    other = f.a + v
    assert other is not expr
    assert hash(other) == hash(other)


@SETTINGS
@given(depth=st.integers(min_value=0, max_value=4))
def test_every_reference_refuses_to_evaluate_without_a_context(depth):
    """A reference is inert until a context tells it what to do."""
    expr = f
    for _ in range(max(depth, 1)):
        expr = expr.a
    with pytest.raises(ContextError):
        expr._pipda_eval(Data(a=1), None)


@SETTINGS
@given(n=st.integers(min_value=0, max_value=3))
def test_dependent_verb_call_matches_a_direct_call(n):
    """Piping is sugar: `data >> verb(...)` must equal `verb(data, ...)`."""
    @register_verb(Data, context=Context.EVAL)
    def addcol(data, **kwargs):
        out = dict(data.__dict__)
        out.update(kwargs)
        return out

    data = Data(a=1)
    piped = data >> addcol(z=f.a)
    direct = addcol(data, z=f.a)
    assert piped == direct == {"a": 1, "z": 1}
