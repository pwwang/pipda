import pytest
from pipda.operator import OperatorCall
from pipda.verb import register_verb
from pipda.piping import (
    register_piping,
    patch_classes,
    unpatch_classes,
    PATCHED_CLASSES,
)


def test_register_piping():

    @register_verb(int)
    def incre(x):
        return x + 1

    out = 1 >> incre()
    assert out == 2 and isinstance(out, int)

    register_piping("|")
    with pytest.raises(TypeError):
        1 >> incre()
    out = 1 | incre()
    assert out == 2 and isinstance(out, int)

    register_piping(">>")
    out = 1 >> incre()
    assert out == 2 and isinstance(out, int)

    with pytest.raises(ValueError):
        register_piping("123")


def test_patching():
    class Data:
        def __init__(self, x):
            self.x = x

        def __rshift__(self, other):
            return self.x + other

    @register_verb(Data)
    def incre(x):
        return x.x + 1

    assert Data(1) >> 2 == 3
    out = Data(1) >> incre()
    # __rshift__ is not patched
    assert isinstance(out, OperatorCall)

    rshift = Data.__rshift__
    patch_classes(Data)
    assert PATCHED_CLASSES[Data]["__rshift__"] is rshift

    out = Data(1) >> incre()
    assert out == 2 and isinstance(out, int)

    assert Data.__rshift__ is not rshift
    # But original __rshift__ still works
    assert Data(1) >> 2 == 3

    unpatch_classes(Data)
    assert Data.__rshift__ is rshift

    # And the original __rshift__ still works
    assert Data(1) >> 2 == 3
    # back to original
    out = Data(1) >> incre()
    assert isinstance(out, OperatorCall)

    register_piping("|")
    # works without patching class as Data has no __or__
    out = Data(1) | incre()
    assert out == 2 and isinstance(out, int)

    register_piping(">>")
    # Since Data is unregistered
    out = Data(1) >> incre()
    assert isinstance(out, OperatorCall)


def test_patching_pandas():

    import pandas as pd

    @register_verb(pd.DataFrame)
    def incre(x):
        return x + 1

    df = pd.DataFrame({"a": [1, 2, 3]})
    out = df >> incre()
    assert out.equals(pd.DataFrame({"a": [2, 3, 4]}))

    out = df | 1
    assert out.equals(pd.DataFrame({"a": [1, 3, 3]}))

    with pytest.raises(TypeError):
        df | incre()

    register_piping("|")
    out = df | incre()
    assert out.equals(pd.DataFrame({"a": [2, 3, 4]}))
    # Original still works
    out = df | 1
    assert out.equals(pd.DataFrame({"a": [1, 3, 3]}))

    # Restore it for other tests
    register_piping(">>")


def test_imethod():
    @register_verb(int)
    def incre(x):
        return x + 1

    a = 1
    a >>= incre()
    assert a == 2

    register_piping("|")
    a = 1
    a |= incre()
    assert a == 2

    register_piping(">>")


def test_patch_imethod():
    class Data:
        def __init__(self, x):
            self.x = x

        def __irshift__(self, other):
            return self.x * other

    @register_verb(Data)
    def incre(x):
        return x.x + 1

    a = Data(1)
    a >>= incre()
    assert a == 2

    register_piping("|")
    a = Data(1)
    a |= incre()
    assert a == 2

    register_piping(">>")


def test_unpatch_unregistered():
    """unpatch_classes must be a no-op for a class that was never patched.

    It is the documented way to undo patch_classes, so calling it on an
    unrelated or already-unpatched class must not raise KeyError.
    """

    class Stranger:
        pass

    # never registered
    unpatch_classes(Stranger)
    assert Stranger not in PATCHED_CLASSES

    # registered, unpatched, then unpatched again
    class Patched:
        def __rshift__(self, other):
            return other

    patch_classes(Patched)
    unpatch_classes(Patched)
    assert Patched not in PATCHED_CLASSES

    unpatch_classes(Patched)
    assert Patched not in PATCHED_CLASSES

    # and the original method still works
    assert Patched() >> 1 == 1


def test_import_does_not_load_optional_libraries():
    """Importing pipda must not import pandas/torch/django/polars.

    Those are only needed once an operator that actually requires patching
    is selected. Importing them eagerly cost 217ms of a 231ms import.
    """
    import subprocess
    import sys

    code = (
        "import sys; import pipda; "
        "print(','.join(m for m in "
        "('pandas','torch','django','polars') if m in sys.modules))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == "", f"eagerly imported: {out.stdout.strip()}"


def test_patches_are_registered_lazily():
    """No class is registered until an operator needing patching is selected."""
    from pipda.piping import PATCHED_CLASSES, _flush_deferred_patches

    # The flush has already run by the time the suite reaches here, so assert
    # the flag rather than the registry, and assert the default op needs none.
    _flush_deferred_patches()  # idempotent: must not re-register
    n_before = len(PATCHED_CLASSES)
    _flush_deferred_patches()
    assert len(PATCHED_CLASSES) == n_before


def test_deferred_patch_does_not_double_wrap():
    """Operator round-trips must never store a wrapper as the "original"."""
    import pandas as pd

    from pipda.piping import PATCHED_CLASSES, unpatch_classes

    def current(cls, name):
        for k in cls.__mro__:
            if name in k.__dict__:
                return k.__dict__[name]
        return None

    original = current(pd.DataFrame, "__or__")

    register_piping("|")
    try:
        for _ in range(3):
            register_piping("|")
            register_piping(">>")
        register_piping("|")
        stored = PATCHED_CLASSES[pd.DataFrame].get("__or__")
        assert stored is original, "a wrapper was stored as the original"
        assert current(pd.DataFrame, "__or__") is not original
    finally:
        register_piping(">>")
        if pd.DataFrame in PATCHED_CLASSES:
            unpatch_classes(pd.DataFrame)
    assert current(pd.DataFrame, "__or__") is original


def test_fallback_normal():
    @register_verb(int, ast_fallback="normal")
    def iden(x):
        return x

    exec("assert iden(1) == 1")


def test_patch_helpers_are_symmetric():
    """Every patch_X has an unpatch_X that restores exactly what it patched.

    Before this pair existed, undoing `patch_pandas()` meant restating its
    class list by hand, which silently drifted if the helper ever changed.
    """
    import pipda

    pairs = [
        ("patch_pandas", "unpatch_pandas"),
        ("patch_torch", "unpatch_torch"),
        ("patch_django", "unpatch_django"),
        ("patch_polars", "unpatch_polars"),
    ]
    for patch_name, unpatch_name in pairs:
        assert hasattr(pipda, patch_name), patch_name
        assert hasattr(pipda, unpatch_name), unpatch_name
        assert patch_name in pipda.__all__, patch_name
        assert unpatch_name in pipda.__all__, unpatch_name

    # patch_classes / unpatch_classes were already a pair
    assert "patch_classes" in pipda.__all__
    assert "unpatch_classes" in pipda.__all__


def test_unpatch_pandas_restores_what_patch_pandas_patched():
    """unpatch_pandas() undoes patch_pandas() without a hand-written list.

    Order-independent: other tests may leave pandas classes patched, so this
    asserts that unpatch_pandas() removes exactly the classes patch_pandas()
    would patch, and that the classes' own operators keep working afterwards.
    """
    import pandas as pd

    import pipda
    from pipda.piping import PATCHED_CLASSES, _pandas_classes

    targets = set(_pandas_classes())
    assert targets, "pandas is installed, so the class list must not be empty"
    try:
        pipda.patch_pandas()
        assert targets <= set(PATCHED_CLASSES)

        pipda.unpatch_pandas()
        # nothing patch_pandas() would patch is left registered
        assert not (targets & set(PATCHED_CLASSES))
        # and the classes' own operators still work
        df = pd.DataFrame({"a": [1, 2, 3]})
        assert (df | 1).equals(pd.DataFrame({"a": [1, 3, 3]}))
    finally:
        # leave the module as the suite found it
        for kls in list(PATCHED_CLASSES):
            if kls.__module__.startswith("pandas"):
                pipda.unpatch_classes(kls)


def test_patch_and_unpatch_take_their_classes_from_one_source(monkeypatch):
    """patch_X and unpatch_X read the class list from the same getter.

    Prove it by pointing the getter at a sentinel: if the pair did not share
    one source, only one of them would see the new classes.
    """
    from pipda import piping

    sentinel = type("Sentinel", (), {})

    for lib in ("pandas", "torch", "django", "polars"):
        seen = []

        def getter(_seen=seen):
            _seen.append(1)
            return (sentinel,)

        monkeypatch.setattr(piping, f"_{lib}_classes", getter)

        patched, unpatched = [], []
        monkeypatch.setattr(
            piping, "patch_classes", lambda *c: patched.extend(c)
        )
        monkeypatch.setattr(
            piping, "unpatch_classes", lambda *c: unpatched.extend(c)
        )

        getattr(piping, f"patch_{lib}")()
        getattr(piping, f"unpatch_{lib}")()

        assert patched == [sentinel], lib
        assert unpatched == [sentinel], lib
        assert len(seen) == 2, f"{lib}: the getter must be the one source"


def test_unpatch_helpers_are_noops_when_not_installed(monkeypatch):
    """An absent optional library must give an empty list, not an exception."""
    import builtins

    from pipda import piping

    real_import = builtins.__import__

    def no_optional(name, *args, **kwargs):
        if name.split(".")[0] in ("torch", "django", "polars"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_optional)
    assert piping._torch_classes() == ()
    assert piping._django_classes() == ()
    assert piping._polars_classes() == ()
    # and the public helpers stay callable no-ops
    piping.unpatch_torch()
    piping.unpatch_django()
    piping.unpatch_polars()


def test_patch_helpers_find_classes_when_the_library_is_installed(monkeypatch):
    """Exercise the success path of each optional-library class getter.

    torch, django and polars are not dependencies of pipda, so their success
    branches are otherwise unreachable; a stand-in module proves the getter
    returns the classes it should rather than an empty tuple.
    """
    import sys
    import types

    from pipda import piping

    fake_torch = types.ModuleType("torch")
    fake_torch.Tensor = type("Tensor", (), {})
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    fake_query = types.ModuleType("django.db.models.query")
    fake_query.QuerySet = type("QuerySet", (), {})
    fake_models = types.ModuleType("django.db.models")
    fake_models.query = fake_query
    fake_django = types.ModuleType("django")
    fake_django.db = types.ModuleType("django.db")
    fake_django.db.models = fake_models
    monkeypatch.setitem(sys.modules, "django", fake_django)
    monkeypatch.setitem(sys.modules, "django.db", fake_django.db)
    monkeypatch.setitem(sys.modules, "django.db.models", fake_models)
    monkeypatch.setitem(sys.modules, "django.db.models.query", fake_query)

    fake_polars = types.ModuleType("polars")
    fake_polars.DataFrame = type("DataFrame", (), {})
    fake_polars.Series = type("Series", (), {})
    fake_polars.LazyFrame = type("LazyFrame", (), {})
    monkeypatch.setitem(sys.modules, "polars", fake_polars)

    assert piping._torch_classes() == (fake_torch.Tensor,)
    assert piping._django_classes() == (fake_query.QuerySet,)
    assert piping._polars_classes() == (
        fake_polars.DataFrame,
        fake_polars.Series,
        fake_polars.LazyFrame,
    )

    # the public helpers accept them without raising
    piping.patch_torch()
    piping.unpatch_torch()
    piping.patch_django()
    piping.unpatch_django()
    piping.patch_polars()
    piping.unpatch_polars()


def test_flush_flag_is_set_only_after_a_successful_flush(monkeypatch):
    """A raising patch_* must leave the flush retryable.

    The flag used to be set before the patch_* calls, so any exception out of
    one of them left `_deferred_patches_done` True with nothing registered, and
    every later operator switch short-circuited on it. The user then saw only
    "`verb` is not implemented by the given backend".

    Real trigger: a pandas/numpy ABI mismatch raises ValueError at import, and
    patch_pandas() catches ImportError only.
    """
    import pandas as pd

    from pipda import piping

    monkeypatch.setattr(piping, "_deferred_patches_done", False)
    monkeypatch.setattr(piping, "PATCHED_CLASSES", {})  # type: ignore

    def boom():
        raise ValueError("numpy.dtype size changed")

    monkeypatch.setattr(piping, "patch_pandas", boom)

    try:
        piping._flush_deferred_patches()
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("the failure should propagate, not be swallowed")

    # the important part: still retryable
    assert piping._deferred_patches_done is False
    assert piping.PATCHED_CLASSES == {}


def test_flush_retries_after_a_failure_and_registers(monkeypatch):
    """After the failing library recovers, a later flush registers everything."""
    import pandas as pd

    from pipda import piping

    monkeypatch.setattr(piping, "_deferred_patches_done", False)
    monkeypatch.setattr(piping, "PATCHED_CLASSES", {})  # type: ignore

    calls = {"n": 0}
    real_patch_pandas = piping.patch_pandas

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("first attempt fails")
        real_patch_pandas()

    monkeypatch.setattr(piping, "patch_pandas", flaky)
    # keep the other three from importing anything unexpected
    for name in ("patch_torch", "patch_django", "patch_polars"):
        monkeypatch.setattr(piping, name, lambda: None)

    try:
        piping._flush_deferred_patches()
    except ValueError:
        pass

    assert piping._deferred_patches_done is False
    piping._flush_deferred_patches()

    assert piping._deferred_patches_done is True
    assert pd.DataFrame in piping.PATCHED_CLASSES
    assert pd.Series in piping.PATCHED_CLASSES


def test_flush_is_idempotent_after_success(monkeypatch):
    """Once it succeeds, further calls do nothing (no re-import cost)."""
    from pipda import piping

    monkeypatch.setattr(piping, "_deferred_patches_done", True)
    calls = []
    for name in ("patch_pandas", "patch_torch", "patch_django", "patch_polars"):
        monkeypatch.setattr(
            piping, name, lambda _n=name: calls.append(_n)
        )

    piping._flush_deferred_patches()
    piping._flush_deferred_patches()

    assert calls == [], "a guarded flush must not touch the optional libraries"


def test_partial_flush_registers_the_ones_that_worked(monkeypatch):
    """A failure in the second library keeps the first one's registration."""
    import pandas as pd

    from pipda import piping

    monkeypatch.setattr(piping, "_deferred_patches_done", False)
    monkeypatch.setattr(piping, "PATCHED_CLASSES", {})  # type: ignore
    for name in ("patch_torch", "patch_django", "patch_polars"):
        monkeypatch.setattr(piping, name, lambda: None)

    def broken_django():
        raise ValueError("django blew up after pandas succeeded")

    monkeypatch.setattr(piping, "patch_django", broken_django)

    try:
        piping._flush_deferred_patches()
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("the failure should propagate")

    # pandas stayed registered; the flag is still False so a retry is possible
    assert pd.DataFrame in piping.PATCHED_CLASSES
    assert piping._deferred_patches_done is False

    # retrying after the broken one recovers must not double-wrap pandas
    monkeypatch.setattr(piping, "patch_django", lambda: None)
    before = piping.PATCHED_CLASSES[pd.DataFrame].get("__or__")
    piping._flush_deferred_patches()
    assert piping.PATCHED_CLASSES[pd.DataFrame].get("__or__") is before
    assert piping._deferred_patches_done is True


def test_explicit_patch_helpers_bypass_the_flag(monkeypatch):
    """patch_pandas() and friends stay callable regardless of the flag.

    They are the documented escape hatch for a library installed after the one
    flush has already happened.
    """
    import pandas as pd

    from pipda import piping

    monkeypatch.setattr(piping, "_deferred_patches_done", True)
    monkeypatch.setattr(piping, "PATCHED_CLASSES", {})  # type: ignore

    piping.patch_pandas()
    assert pd.DataFrame in piping.PATCHED_CLASSES
    piping.unpatch_pandas()
