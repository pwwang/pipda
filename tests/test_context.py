from pipda.context import (
    Context,
    ContextSelect,
    ContextEval,
    ContextPending,
)
from pipda import evaluate_expr, Symbolic


def test_context_select():
    cs = ContextSelect()
    assert cs.getattr(None, "a", 1) == "a"
    assert cs.getitem(None, 1, 1) == 1


def test_context_eval():
    ce = ContextEval()
    lst = []
    assert ce.getattr(lst, "__len__", 1) == lst.__len__
    assert ce.getitem([1, 2], 0, 1) == 1


def test_user_context():
    class MyContext(ContextEval):
        def getitem(self, parent, ref, level):
            return parent[ref] * 2

        def getattr(self, parent, ref, level):
            return level

    ce = MyContext()
    f = Symbolic()
    out = evaluate_expr(f[1], [1, 2], ce)
    assert out == 4 and isinstance(out, int)

    out = evaluate_expr(f.a.b.c, 1, ce)
    assert out == 3 and isinstance(out, int)


def test_context_pending_defers_references():
    """PENDING hands references back instead of evaluating them.

    It used to raise ContextError, which made it usable only as a verb's main
    context: everything else that reached it -- `kw_context`, a direct
    `evaluate_expr`, a nested call -- blew up.
    """
    from pipda.reference import ReferenceAttr, ReferenceItem

    f = Symbolic()
    cp = ContextPending()

    attr = cp.getattr(f, "a", 1)
    assert isinstance(attr, ReferenceAttr)
    assert str(attr) == "a"

    item = cp.getitem(f, "a", 1)
    assert isinstance(item, ReferenceItem)
    assert str(item) == "a"


def test_context():
    assert isinstance(Context.PENDING.value, ContextPending)
    assert isinstance(Context.SELECT.value, ContextSelect)
    assert isinstance(Context.EVAL.value, ContextEval)


def test_evaluate_expr_defers_under_pending():
    """`evaluate_expr` returns the expression untouched under PENDING.

    This runs before any parent is evaluated, which is what lets the
    reference rebuild in `ContextPending.getattr/getitem` keep its symbolic
    parent instead of being rebuilt around the data.
    """
    f = Symbolic()
    data = {"a": 1}

    for expr in (f.a, f["a"], f.a.b, f["a"]["b"], f["a"] * 2):
        out = evaluate_expr(expr, data, Context.PENDING)
        assert out is expr


def test_reference_rebuild_keeps_its_level():
    """A rebuilt reference is indistinguishable from the original."""
    f = Symbolic()

    for expr in (f.a, f.a.b, f["a"], f["a"]["b"], f.a["b"], f["a"].b):
        out = expr._pipda_eval({"a": {"b": 1}}, Context.PENDING)
        assert type(out) is type(expr)
        assert str(out) == str(expr)
        assert out._pipda_level == expr._pipda_level


def test_pending_still_resolves_once_a_real_context_is_given():
    """Deferral is not a dead end: the same expression still evaluates."""
    f = Symbolic()

    expr = f["a"]  # bound once: f["a"] builds a new object on every access
    deferred = evaluate_expr(expr, {"a": 1}, Context.PENDING)
    assert deferred is expr

    assert evaluate_expr(deferred, {"a": 1}, Context.EVAL) == 1
    assert evaluate_expr(deferred, {"a": 1}, Context.SELECT) == "a"
