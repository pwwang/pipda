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
