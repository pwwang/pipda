"""Provide utilities"""
from __future__ import annotations

import ast
import sys
from enum import Enum
from functools import singledispatch
from typing import Any, Callable
import warnings

from .context import ContextPending, ContextType
from .piping import PIPING_OPS, PipeableCall

DEFAULT_BACKEND = "_default"

# (frame.f_code, frame.f_lasti) -> ast operator node, False, or _NO_NODE
_IS_PIPING_CACHE: dict[tuple[Any, int], Any] = {}
_IS_PIPING_CACHE_MAXSIZE = 4096
_NO_NODE = object()


class PipeableCallCheckWarning(Warning):
    """Warns when checking verb is called normally or using piping"""


class MultiImplementationsWarning(Warning):
    """Warns when multiple implementations are found"""


class PipeableCallCheckError(Exception):
    """Raises when checking verb is called normally or using piping"""


class TypeHolder:
    """A holder for a type that indicates the function passed to
    register_verb or register_func is a placeholder (typically raising
    NotImplementedError), not a real implementation.
    """


def update_user_wrapper(
    x: Callable,
    name: str | None,
    qualname: str | None,
    doc: str | None,
    module: str | None,
) -> None:
    """Update the wrapper with user specified values"""
    if name:
        x.__name__ = name
    if qualname:
        x.__qualname__ = qualname
    if doc:
        x.__doc__ = doc
    if module:
        x.__module__ = module


def is_piping(pipeable: str, fallback: str) -> bool:
    """Check if the pipeable is called with piping.

    Example:
        >>> data >> verb(...)
        >>> data >>= verb(...)

    Args:
        pipeable: The name of the verb, used in warning or exception messaging
        fallback: What if the AST node fails to retrieve?
            piping - Suppose this verb is called like `data >> verb(...)`
            normal - Suppose this verb is called like `verb(data, ...)`
            piping_warning - Suppose piping call, but show a warning
            normal_warning - Suppose normal call, but show a warning
            raise - Raise an error

    Returns:
        True if it is a piping verb call, otherwise False
    """
    try:
        frame = sys._getframe(2)
    except (ValueError, AttributeError):
        # Not enough frames (or no `_getframe`): use the fallback directly
        # and leave the cache alone.
        return _resolve_fallback(pipeable, fallback)

    key = (frame.f_code, frame.f_lasti)
    try:
        cached = _IS_PIPING_CACHE[key]
    except KeyError:
        # `executing` costs ~7.5ms to import, so only pay for it on a miss.
        from executing import Source  # type: ignore

        node = Source.executing(frame).node
        if not node:
            cached = _NO_NODE
        else:
            try:
                parent = node.parent
            except AttributeError:  # pragma: no cover
                cached = False
            else:
                if (
                    isinstance(parent, ast.BinOp)
                    and parent.right is node
                ) or (
                    isinstance(parent, ast.AugAssign)
                    and parent.value is node
                ):
                    cached = parent.op
                else:
                    cached = False

        if len(_IS_PIPING_CACHE) >= _IS_PIPING_CACHE_MAXSIZE:
            _IS_PIPING_CACHE.clear()
        _IS_PIPING_CACHE[key] = cached

    if cached is _NO_NODE:
        # The AST was unavailable; the fallback may change per call.
        return _resolve_fallback(pipeable, fallback)
    if cached is False:
        return False

    # Compare the cached node against the current piping operator, so
    # `register_piping()` changes take effect without a new AST lookup.
    return isinstance(
        cached, PIPING_OPS[PipeableCall.PIPING][1]  # type: ignore
    )


def _resolve_fallback(pipeable: str, fallback: str) -> bool:
    """Resolve the configured fallback when AST detection is unavailable."""
    if fallback == "normal":
        return False
    if fallback == "piping":
        return True
    if fallback == "normal_warning":
        warnings.warn(
            f"Failed to detect AST node calling `{pipeable}`, "
            "assuming a normal call.",
            PipeableCallCheckWarning,
        )
        return False
    if fallback == "piping_warning":
        warnings.warn(
            f"Failed to detect AST node calling `{pipeable}`, "
            "assuming a piping call.",
            PipeableCallCheckWarning,
        )
        return True

    raise PipeableCallCheckError(
        f"Failed to detect AST node calling `{pipeable}` "
        "without a fallback solution."
    )


def evaluate_expr(
    expr: Any,
    data: Any,
    context: ContextType | None,
) -> Any:
    """Evaluate a mixed expression"""
    if isinstance(context, Enum):
        context = context.value

    if isinstance(context, ContextPending):
        # PENDING defers: hand the expression back untouched, so the caller
        # can evaluate it later against a context of its own choosing. This
        # runs before any parent is evaluated, so a reference rebuilt by
        # ContextPending.getattr/getitem still has its symbolic parent.
        return expr

    if hasattr(expr.__class__, "_pipda_eval"):
        # Not only for Expression objects, but also
        # allow customized classes
        return expr._pipda_eval(data, context)

    if isinstance(expr, (tuple, list, set, frozenset)):
        # In case it's subclass
        return expr.__class__(
            (evaluate_expr(elem, data, context) for elem in expr)
        )

    if isinstance(expr, slice):
        return slice(
            evaluate_expr(expr.start, data, context),
            evaluate_expr(expr.stop, data, context),
            evaluate_expr(expr.step, data, context),
        )

    if isinstance(expr, dict):
        # Keys are evaluated too: a reference used as a key is an expression
        # like any other, and leaving it live meant it silently survived
        # evaluation. A key that evaluates to an unhashable value raises
        # TypeError from the dict constructor, which is the honest outcome.
        return expr.__class__(
            {
                (
                    key
                    if type(key) is str
                    else evaluate_expr(key, data, context)
                ): evaluate_expr(val, data, context)
                for key, val in expr.items()
            }
        )
    return expr


@singledispatch
def has_expr(expr: Any) -> bool:
    """Check if expr has any Expression object in it"""
    from .expression import Expression

    return isinstance(expr, Expression)


@has_expr.register(tuple)
@has_expr.register(list)
@has_expr.register(set)
@has_expr.register(frozenset)
def _(expr: Any) -> Any:
    return any(has_expr(elem) for elem in expr)


@has_expr.register(slice)
def _(expr: Any) -> Any:
    return has_expr((expr.start, expr.stop, expr.step))


@has_expr.register(dict)
def _(expr: Any) -> Any:
    # Keys count too, so a dict whose expression sits in a key is still
    # deferred by dispatch instead of being passed through untouched.
    return any(
        has_expr(key) or has_expr(val) for key, val in expr.items()
    )
