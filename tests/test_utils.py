import warnings
from types import SimpleNamespace

import pytest

from pipda import (
    register_verb,
    register_func,
    register_piping,
    VerbCall,
    Symbolic,
    evaluate_expr,
    Context,
)
from pipda import utils as pipda_utils
from pipda.utils import (
    PipeableCallCheckWarning,
    PipeableCallCheckError,
    has_expr,
)


def test_is_piping_verbcall_normal():
    @register_verb(int)
    def iden(x):
        return x

    # AST node in pytest's asserts can't be detected
    # fallbacks to normal call
    # 04-15-2026: not anymore, it can be detected now
    # use exec instead to test the fallback
    with pytest.warns(PipeableCallCheckWarning):
        # assert (1 >> iden()) == 1 and isinstance(1 >> iden(), int)
        exec("assert (1 >> iden()) == 1 and isinstance(1 >> iden(), int)")

    # So it doesn't work with piping call
    with pytest.warns(PipeableCallCheckWarning):
        exec("assert isinstance(iden(1), VerbCall)")

    # AST node can be detected here
    a = 1 >> iden()
    assert a == 1 and isinstance(a, int)

    @register_verb(int, ast_fallback="normal")
    def iden2(x):
        return x

    # no warning
    assert iden2(1) == 1 and isinstance(iden2(1), int)


def test_is_piping_verbcall_piping():
    @register_verb(int, ast_fallback="piping")
    def iden(x):
        return x

    exec("assert isinstance(iden(1), VerbCall)")

    assert (1 >> iden()) == 1 and isinstance(1 >> iden(), int)

    a = iden(1)
    assert a == 1 and isinstance(a, int)


def test_is_piping_verbcall_normal_warning():
    @register_verb(int, ast_fallback="normal_warning")
    def iden(x):
        return x

    # AST node in pytest's asserts can't be detected
    # fallbacks to normal call
    with pytest.warns(PipeableCallCheckWarning):
        exec("assert iden(1) == 1 and isinstance(iden(1), int)")

    # So it doesn't work with piping call
    with pytest.warns(PipeableCallCheckWarning), pytest.raises(TypeError):
        exec("assert (1 >> iden()) == 1")

    # AST node can be detected here
    # No warnings
    a = 1 >> iden()
    assert a == 1 and isinstance(a, int)


def test_is_piping_verbcall_piping_warning():
    @register_verb(int, ast_fallback="piping_warning")
    def iden(x):
        return x

    with pytest.warns(PipeableCallCheckWarning):
        exec("assert isinstance(iden(1), VerbCall)")

    with pytest.warns(PipeableCallCheckWarning):
        exec("assert (1 >> iden()) == 1 and isinstance(1 >> iden(), int)")

    a = iden(1)
    assert a == 1 and isinstance(a, int)


def test_is_piping_verbcall_raise():
    @register_verb(int, ast_fallback="raise")
    def iden(x):
        return x

    with pytest.raises(PipeableCallCheckError):
        exec("assert iden(1)")

    with pytest.raises(PipeableCallCheckError):
        exec("assert 1 >> iden()")

    a = iden(1)
    assert a == 1 and isinstance(a, int)

    a = 1 >> iden()
    assert a == 1 and isinstance(a, int)


def test_has_expr():
    f = Symbolic()

    assert has_expr(f)
    assert not has_expr(1)
    assert has_expr(f + 1)
    assert has_expr([f])
    assert has_expr(slice(f, f + 1))
    assert has_expr({"a": f})


def test_evaluate_expr():
    class FakeExpr:
        def _pipda_eval(self, data, context):
            return str(data)

    assert evaluate_expr(2, 1, Context.EVAL) == 2
    assert evaluate_expr(FakeExpr(), 1, Context.EVAL) == "1"
    assert evaluate_expr([FakeExpr()], 1, Context.EVAL) == ["1"]
    assert evaluate_expr(
        slice(FakeExpr(), FakeExpr()), 1, Context.EVAL
    ) == slice("1", "1")
    assert evaluate_expr({"a": FakeExpr()}, 1, Context.EVAL) == {"a": "1"}


def test_frozenset_is_handled_like_set():
    """frozenset must be walked exactly as set is, in both directions.

    `evaluate_expr` and `has_expr` special-case tuple/list/set but not
    frozenset, so an Expression inside a frozenset leaked through unevaluated.
    A registered function then ran immediately instead of deferring, with a
    live Symbolic in its arguments.
    """
    from pipda import FunctionCall, evaluate_expr
    from pipda.utils import has_expr

    f = Symbolic()

    # has_expr
    assert has_expr(frozenset([f])) is True
    assert has_expr(frozenset()) is False
    assert has_expr(frozenset([1, 2])) is False
    assert has_expr(frozenset([f])) == has_expr(set([f]))

    # evaluate_expr descends, and keeps the container type
    out = evaluate_expr(frozenset([f]), 42, Context.EVAL)
    assert out == frozenset({42})
    assert type(out) is frozenset
    assert evaluate_expr(frozenset([1, 2]), 42, Context.EVAL) == frozenset(
        {1, 2}
    )

    # a nested frozenset inside a tuple is reached too
    nested = evaluate_expr((frozenset([f]),), 7, Context.EVAL)
    assert nested == (frozenset({7}),)

    # a registered function defers, exactly as it does for set
    @register_func
    def take(xs):
        return xs

    call = take(frozenset([f]))
    assert isinstance(call, FunctionCall)
    assert call._pipda_eval(9, Context.EVAL) == frozenset({9})
    assert take({f})._pipda_eval(9, Context.EVAL) == {9}


_FRAME_FAILURES = [
    (ValueError, "normal", False, False),
    (ValueError, "piping", True, False),
    (ValueError, "normal_warning", False, True),
    (ValueError, "piping_warning", True, True),
    (ValueError, "raise", None, False),
    (AttributeError, "normal", False, False),
    (AttributeError, "piping", True, False),
    (AttributeError, "normal_warning", False, True),
    (AttributeError, "piping_warning", True, True),
    (AttributeError, "raise", None, False),
]


@pytest.mark.parametrize(
    "exc, fallback, expected, warns",
    _FRAME_FAILURES,
)
def test_is_piping_frame_failure_uses_fallback(
    monkeypatch, exc, fallback, expected, warns
):
    """A stack too shallow for `sys._getframe(2)` follows the fallback."""

    def no_frame(*args, **kwargs):
        raise exc("call stack is not deep enough")

    monkeypatch.setattr(
        pipda_utils, "sys", SimpleNamespace(_getframe=no_frame)
    )
    pipda_utils._IS_PIPING_CACHE.clear()

    if fallback == "raise":
        with pytest.raises(pipda_utils.PipeableCallCheckError):
            pipda_utils.is_piping("foo", fallback)
    elif warns:
        with pytest.warns(pipda_utils.PipeableCallCheckWarning):
            assert pipda_utils.is_piping("foo", fallback) is expected
    else:
        assert pipda_utils.is_piping("foo", fallback) is expected

    # A missing frame must not populate the call-site cache.
    assert pipda_utils._IS_PIPING_CACHE == {}


def test_is_piping_caches_per_call_site(monkeypatch):
    """Repeated calls at one site resolve the AST only once."""
    import executing

    @register_verb(int)
    def inc(x):
        return x + 1

    calls = []
    original = executing.Source.executing.__func__

    def counting(cls, frame_or_tb):
        calls.append(frame_or_tb)
        return original(cls, frame_or_tb)

    monkeypatch.setattr(
        executing.Source, "executing", classmethod(counting)
    )
    pipda_utils._IS_PIPING_CACHE.clear()

    normal = []
    piped = []
    for _ in range(5):
        normal.append(inc(1))
        piped.append(1 >> inc())

    assert normal == [2, 2, 2, 2, 2]
    assert piped == [2, 2, 2, 2, 2]
    # One lookup per distinct call site, then cache hits only.
    assert len(calls) == 2


def test_is_piping_cache_tracks_operator_switch():
    """A cached operator node, not a cached bool, follows `register_piping`."""

    @register_verb(int, ast_fallback="raise")
    def inc(x):
        return x + 1

    def pipe_it():
        return 1 >> inc()

    register_piping(">>")
    try:
        assert pipe_it() == 2

        register_piping("|")
        # The cached node is `>>`; under `|` it must not count as piping,
        # or `inc(1)` would defer and `1 >> VerbCall` would not raise.
        with pytest.raises(TypeError):
            pipe_it()

        register_piping(">>")
        # The same cached call site is piping again.
        assert pipe_it() == 2
    finally:
        register_piping(">>")


def test_is_piping_no_node_fallback_is_dynamic():
    """`_NO_NODE` sites re-run the fallback on every call."""

    @register_verb(int, ast_fallback="piping_warning")
    def inc(x):
        return x + 1

    namespace = {"inc": inc, "fb": "piping_warning"}
    code = compile(
        "inc(1, __ast_fallback=fb) + (2 >> inc(__ast_fallback=fb))",
        "<is_piping-no-node>",
        "exec",
    )
    pipda_utils._IS_PIPING_CACHE.clear()

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        exec(code, namespace)
    # Both calls on the same line fall back independently.
    assert len(caught) == 2
    assert all(
        issubclass(warning.category, PipeableCallCheckWarning)
        for warning in caught
    )

    # Repeating the same compiled code must warn again on every call.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        exec(code, namespace)
    assert len(caught) == 2

    # A per-call `__ast_fallback` is honoured on a cache hit.
    namespace["fb"] = "piping"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        exec(code, namespace)
    assert caught == []

    namespace["fb"] = "piping_warning"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        exec(code, namespace)
    assert len(caught) == 2

    # The wrapper-level `ast_fallback` is dynamic at one exec site too.
    namespace2 = {"inc": inc}
    code2 = compile(
        "inc(1) + (2 >> inc())", "<is_piping-no-node-attr>", "exec"
    )
    inc.ast_fallback = "piping"
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            exec(code2, namespace2)
        assert caught == []
    finally:
        inc.ast_fallback = "piping_warning"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        exec(code2, namespace2)
    assert len(caught) == 2

    # The piping fallback really returns a deferred call.
    namespace["fb"] = "piping"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        exec("result = inc(1, __ast_fallback=fb)", namespace)
    assert caught == []
    assert isinstance(namespace["result"], VerbCall)


def test_is_piping_cache_evicts_at_maxsize(monkeypatch):
    """The cache clears itself once it reaches the size limit."""

    @register_verb(int, ast_fallback="normal")
    def inc(x):
        return x + 1

    monkeypatch.setattr(pipda_utils, "_IS_PIPING_CACHE_MAXSIZE", 2)
    pipda_utils._IS_PIPING_CACHE.clear()

    # Distinct constants keep the code objects unequal (they compare by
    # value), so each is a separate call site.
    for i, name in enumerate(("a", "b", "c")):
        exec(
            compile(f"inc({i})", f"<cache-{name}>", "exec"),
            {"inc": inc},
        )
        assert len(pipda_utils._IS_PIPING_CACHE) <= 2

    # The third distinct call site evicted the two earlier ones.
    assert len(pipda_utils._IS_PIPING_CACHE) == 1
    pipda_utils._IS_PIPING_CACHE.clear()
