from __future__ import annotations

import ast
import functools
from abc import ABC
from typing import Type, Dict, Callable

from .expression import Expression

PIPING_OPS = {
    # op: (method, ast node, numpy ufunc name)
    ">>": ("__rrshift__", ast.RShift, "right_shift"),
    "|": ("__ror__", ast.BitOr, "bitwise_or"),
    "//": ("__rfloordiv__", ast.FloorDiv, "floor_divide"),
    "@": ("__rmatmul__", ast.MatMult, "matmul"),
    "%": ("__rmod__", ast.Mod, "remainder"),
    "&": ("__rand__", ast.BitAnd, "bitwise_and"),
    "^": ("__rxor__", ast.BitXor, "bitwise_xor"),
}

PATCHED_CLASSES: Dict[Type, Dict[str, Callable]] = {
    # kls:
    #    {}  # registered but not patched
    #    {"method": <method>, "imethod": <imethod>}  # patched
}


class PipeableCall(Expression, ABC):
    """A pipeable call that waits for the data to be piped in

    >>> data >> pipeable_call(...)
    """
    PIPING: str | None = None


def _patch_cls_method(kls: Type, method: str) -> None:
    """Borrowed from https://github.com/sspipe/sspipe"""
    try:
        original = getattr(kls, method)
    except AttributeError:
        return

    PATCHED_CLASSES[kls][method] = original

    @functools.wraps(original)
    def wrapper(self, x, *args, **kwargs):
        if isinstance(x, PipeableCall):
            return NotImplemented
        return original(self, x, *args, **kwargs)

    setattr(kls, method, wrapper)


def _unpatch_cls_method(kls: Type, method: str) -> None:
    if method in PATCHED_CLASSES[kls]:
        setattr(kls, method, PATCHED_CLASSES[kls].pop(method))


def _patch_cls_operator(kls: Type, op: str | None) -> None:
    if op is None:  # pragma: no cover
        return
    method = PIPING_OPS[op][0].replace("__r", "__")
    imethod = PIPING_OPS[op][0].replace("__r", "__i")
    _patch_cls_method(kls, method)
    _patch_cls_method(kls, imethod)


def _unpatch_cls_operator(kls: Type, op: str | None) -> None:
    if op is None:  # pragma: no cover
        return
    method = PIPING_OPS[op][0].replace("__r", "__")
    imethod = PIPING_OPS[op][0].replace("__r", "__i")
    _unpatch_cls_method(kls, method)
    _unpatch_cls_method(kls, imethod)


def patch_classes(*classes: Type) -> None:
    """Patch the classes in case it has piping operator defined

    For example, DataFrame.__or__ has already been defined, so we need to
    patch it to force it to use __ror__ of PipeableCall if `|` is registered
    for piping.

    Args:
        classes: The classes to patch
    """
    for kls in classes:
        if kls not in PATCHED_CLASSES:
            PATCHED_CLASSES[kls] = {}

        if not PATCHED_CLASSES[kls]:
            _patch_cls_operator(kls, PipeableCall.PIPING)


def unpatch_classes(*classes: Type) -> None:
    """Unpatch the classes

    Args:
        classes: The classes to unpatch
    """
    for kls in classes:
        if kls not in PATCHED_CLASSES:
            # Never registered (or already unpatched): nothing to restore.
            continue
        if PATCHED_CLASSES[kls]:
            _unpatch_cls_operator(kls, PipeableCall.PIPING)
        # Don't patch it in the future
        del PATCHED_CLASSES[kls]


def _patch_all(op: str) -> None:
    """Patch all registered classes that has the operator defined

    Args:
        op: The operator used for piping
            Avaiable:  ">>", "|", "//", "@", "%", "&" and "^"
        un: Unpatch the classes
    """
    for kls in PATCHED_CLASSES:
        _patch_cls_operator(kls, op)


def _unpatch_all(op: str) -> None:
    """Unpatch all registered classes

    Args:
        op: The operator used for piping
            Avaiable:  ">>", "|", "//", "@", "%", "&" and "^"
    """
    for kls in PATCHED_CLASSES:
        _unpatch_cls_operator(kls, op)


def register_piping(op: str) -> None:
    """Register the piping operator for verbs

    Args:
        op: The operator used for piping
            Avaiable:  ">>", "|", "//", "@", "%", "&" and "^"
    """
    if op not in PIPING_OPS:
        raise ValueError(f"Unsupported piping operator: {op}")

    from .verb import VerbCall

    if PipeableCall.PIPING:
        curr_method = PIPING_OPS[PipeableCall.PIPING][0]
        verb_orig_method = VerbCall.__orig_opmethod__  # type: ignore
        setattr(VerbCall, curr_method, verb_orig_method)
        _unpatch_all(PipeableCall.PIPING)
        # Registering the patched classes runs here, while the operator is
        # still the old one, so the registration itself patches nothing and
        # `_patch_all(op)` below is the only patch.
        _flush_deferred_patches()

    PipeableCall.PIPING = op
    VerbCall.__orig_opmethod__ = getattr(  # type: ignore
        VerbCall,
        PIPING_OPS[op][0],
    )
    setattr(VerbCall, PIPING_OPS[op][0], VerbCall._pipda_eval)

    _patch_all(op)


def _pandas_classes() -> tuple[Type, ...]:
    """The pandas and modin classes pipda patches, or () if not installed."""
    classes: list[Type] = []
    try:
        import pandas  # type: ignore

        classes += [
            pandas.DataFrame,
            pandas.Series,
            pandas.Index,
            pandas.Categorical,
        ]
    except ImportError:
        pass

    try:  # pragma: no cover
        from modin import pandas as modin_pandas  # pyright: ignore

        classes += [
            modin_pandas.DataFrame,
            modin_pandas.Series,
            modin_pandas.Index,
            modin_pandas.Categorical,
        ]
    except ImportError:
        pass

    return tuple(classes)


def _torch_classes() -> tuple[Type, ...]:
    """The torch classes pipda patches, or () if not installed."""
    try:  # pragma: no cover
        import torch  # pyright: ignore
    except ImportError:
        return ()
    return (torch.Tensor,)


def _django_classes() -> tuple[Type, ...]:
    """The django classes pipda patches, or () if not installed."""
    try:  # pragma: no cover
        from django.db.models import query  # pyright: ignore
    except ImportError:
        return ()
    return (query.QuerySet,)


def _polars_classes() -> tuple[Type, ...]:
    """The polars classes pipda patches, or () if not installed."""
    try:  # pragma: no cover
        import polars  # pyright: ignore
    except ImportError:
        return ()
    return (polars.DataFrame, polars.Series, polars.LazyFrame)


def patch_pandas() -> None:
    """Patch pandas to work with pipda piping"""
    patch_classes(*_pandas_classes())


def unpatch_pandas() -> None:
    """Restore the classes patched by `patch_pandas()`

    The counterpart of `patch_pandas()`, so undoing it does not require
    restating the class list.
    """
    unpatch_classes(*_pandas_classes())


def patch_torch() -> None:
    """Patch torch to work with pipda piping"""
    patch_classes(*_torch_classes())


def unpatch_torch() -> None:
    """Restore the classes patched by `patch_torch()`"""
    unpatch_classes(*_torch_classes())


def patch_django() -> None:
    """Patch django to work with pipda piping"""
    patch_classes(*_django_classes())


def unpatch_django() -> None:
    """Restore the classes patched by `patch_django()`"""
    unpatch_classes(*_django_classes())


def patch_polars() -> None:
    """Patch polars to work with pipda piping"""
    patch_classes(*_polars_classes())


def unpatch_polars() -> None:
    """Restore the classes patched by `patch_polars()`"""
    unpatch_classes(*_polars_classes())


# Importing pipda must not import pandas, torch, django or polars: that cost
# 217ms of a 231ms import. The classes are registered the first time an
# operator that actually needs patching is selected. The default `>>` needs
# none, so this is behaviourally identical to registering at import time.
_deferred_patches_done = False


def _flush_deferred_patches() -> None:
    """Register the classes of the optional libraries, once.

    The flag is set only after every library has been registered. Setting it
    first left it True with nothing registered when a patch_* raised, and every
    later operator switch then short-circuited on it -- so one broken optional
    library permanently disabled patching, surfacing only as `not implemented
    by the given backend`. Retrying is safe because patch_classes() skips a
    class it has already patched.

    A library that is not installed at this point is skipped for the rest of
    the process. Install it first, or call patch_pandas() and friends
    explicitly, which are not gated by this flag.
    """
    global _deferred_patches_done
    if _deferred_patches_done:
        return

    patch_pandas()
    patch_torch()
    patch_django()
    patch_polars()
    _deferred_patches_done = True
