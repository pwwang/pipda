"""Provides the abstract class Expression"""
from __future__ import annotations

from abc import ABC, abstractmethod
from functools import partialmethod
from typing import TYPE_CHECKING, Any, Callable, ClassVar

from .context import ContextBase

if TYPE_CHECKING:
    from .operator import Operator, OperatorCall
    from .function import FunctionCall
    from .reference import ReferenceAttr, ReferenceItem

OPERATORS = {
    # op, right
    "add": ("+", False),
    "radd": ("+", True),
    "sub": ("-", False),
    "rsub": ("-", True),
    "mul": ("*", False),
    "rmul": ("*", True),
    "matmul": ("@", False),
    "rmatmul": ("@", True),
    "truediv": ("/", False),
    "rtruediv": ("/", True),
    "floordiv": ("//", False),
    "rfloordiv": ("//", True),
    "mod": ("%", False),
    "rmod": ("%", True),
    "lshift": ("<<", False),
    "rlshift": ("<<", True),
    "rshift": (">>", False),
    "rrshift": (">>", True),
    "and_": ("&", False),
    "rand_": ("&", True),
    "xor": ("^", False),
    "rxor": ("^", True),
    "or_": ("|", False),
    "ror_": ("|", True),
    "pow": ("**", False),
    "rpow": ("**", True),
    "lt": ("<", False),
    "le": ("<=", False),
    "eq" : ("==", False),
    "ne" : ("!=", False),
    "gt": (">", False),
    "ge": (">=", False),
    "neg": ("-", False),
    "pos": ("+", False),
    "invert": ("~", False),
}


# Late-bound collaborators. These modules import Expression, so importing
# them at module scope would be circular; importing them on every call put the
# relative-import machinery in the hottest path. Resolve once, keep the class.
_ReferenceAttr: Any = None
_ReferenceItem: Any = None
_Operator: Any = None
_OperatorCall: Any = None
_PipeableCall: Any = None


class Expression(ABC):
    """The abstract Expression class"""

    _pipda_operator: ClassVar[Operator | None] = None

    @staticmethod
    def _pipda_array_ufunc(
        ufunc: Callable,
        x: Any,
        *args: Any,
        kind: str,
        **kwargs: Any,
    ) -> FunctionCall:
        """Allow numpy array function to work on Expression objects"""
        return ufunc(x, *args, **kwargs)

    def __array_function__(self, func, types, args, kwargs):
        from .function import FunctionCall
        return FunctionCall(
            self.__class__._pipda_array_ufunc,
            func,
            *args,
            kind="function",
            **kwargs,
        )

    def __array_ufunc__(
        self,
        ufunc: Callable,
        method: str,
        *inputs: Any,
        **kwargs: Any,
    ) -> FunctionCall:
        """Allow numpy ufunc to work on Expression objects"""
        from .function import FunctionCall
        from .piping import PIPING_OPS, PipeableCall

        # Kept first: a single-input call has no inputs[1] to inspect.
        op_ufunc = PIPING_OPS[PipeableCall.PIPING][2]  # type: ignore
        if (
            len(inputs) == 2
            and method == "__call__"
            and ufunc.__name__ == op_ufunc
            and isinstance(inputs[1], PipeableCall)
        ):
            # We can't patch numpy.
            # So make
            # np.ndarray([1, 2]) >> verb()
            # work
            return inputs[1]._pipda_eval(inputs[0])

        if method != "__call__":
            ufunc = getattr(ufunc, method)

        return FunctionCall(
            self.__class__._pipda_array_ufunc,
            ufunc,
            *inputs,
            kind="ufunc",
            **kwargs,
        )

    def __hash__(self) -> int:
        """Make it hashable"""
        return hash(id(self))

    def __getattr__(self, name: str) -> ReferenceAttr:
        """Whenever `expr.attr` is encountered,
        return a ReferenceAttr object"""
        global _ReferenceAttr
        if name.startswith("_pipda_"):
            # Avoid recursion
            raise AttributeError

        if name.startswith("__") and name.endswith("__"):
            # Dunder lookups are protocol probes (copy, pickle, numpy, ...),
            # not column references. Returning a ReferenceAttr here makes
            # those protocols misbehave (e.g. copy.deepcopy returns a
            # FunctionCall). Use `f["__name__"]` to reference such a column.
            raise AttributeError(name)

        cls = _ReferenceAttr
        if cls is None:
            from .reference import ReferenceAttr

            cls = _ReferenceAttr = ReferenceAttr
        return cls(self, name)

    def __getitem__(self, item: Any) -> ReferenceItem:
        """Whenever `expr[item]` is encountered,
        return a ReferenceAttr object"""
        global _ReferenceItem
        cls = _ReferenceItem
        if cls is None:
            from .reference import ReferenceItem

            cls = _ReferenceItem = ReferenceItem
        return cls(self, item)

    def _op_method(self, op: str, *operands: Any) -> OperatorCall:
        """Handle the operators"""
        global _Operator, _OperatorCall, _PipeableCall
        if _Operator is None:
            from .operator import Operator, OperatorCall
            from .piping import PipeableCall

            _Operator, _OperatorCall, _PipeableCall = (
                Operator,
                OperatorCall,
                PipeableCall,
            )
        if Expression._pipda_operator is None:
            Expression._pipda_operator = _Operator()

        # Let the verb/pipeable func handle it
        if (
            not OPERATORS[op][1]
            and _REVERSE_PIPING.get(op) == _PipeableCall.PIPING
            and isinstance(operands[0], _PipeableCall)
        ):
            return NotImplemented

        op_func = getattr(Expression._pipda_operator, op)
        return _OperatorCall(op_func, op, self, *operands)

    # Make sure the operators connect all expressions into one
    __add__ = partialmethod(_op_method, "add")
    __radd__ = partialmethod(_op_method, "radd")
    __sub__ = partialmethod(_op_method, "sub")
    __rsub__ = partialmethod(_op_method, "rsub")
    __mul__ = partialmethod(_op_method, "mul")
    __rmul__ = partialmethod(_op_method, "rmul")
    __matmul__ = partialmethod(_op_method, "matmul")
    __rmatmul__ = partialmethod(_op_method, "rmatmul")
    __truediv__ = partialmethod(_op_method, "truediv")
    __rtruediv__ = partialmethod(_op_method, "rtruediv")
    __floordiv__ = partialmethod(_op_method, "floordiv")
    __rfloordiv__ = partialmethod(_op_method, "rfloordiv")
    __mod__ = partialmethod(_op_method, "mod")
    __rmod__ = partialmethod(_op_method, "rmod")
    __lshift__ = partialmethod(_op_method, "lshift")
    __rlshift__ = partialmethod(_op_method, "rlshift")
    __rshift__ = partialmethod(_op_method, "rshift")
    __rrshift__ = partialmethod(_op_method, "rrshift")
    __and__ = partialmethod(_op_method, "and_")
    __rand__ = partialmethod(_op_method, "rand_")
    __xor__ = partialmethod(_op_method, "xor")
    __rxor__ = partialmethod(_op_method, "rxor")
    __or__ = partialmethod(_op_method, "or_")
    __ror__ = partialmethod(_op_method, "ror_")
    __pow__ = partialmethod(_op_method, "pow")
    __rpow__ = partialmethod(_op_method, "rpow")
    # __contains__() is forced into bool
    # __contains__ = partialmethod(_op_method, 'contains')

    __lt__ = partialmethod(_op_method, "lt")
    __le__ = partialmethod(_op_method, "le")
    __eq__ = partialmethod(_op_method, "eq")  # type: ignore
    __ne__ = partialmethod(_op_method, "ne")  # type: ignore
    __gt__ = partialmethod(_op_method, "gt")
    __ge__ = partialmethod(_op_method, "ge")
    __neg__ = partialmethod(_op_method, "neg")
    __pos__ = partialmethod(_op_method, "pos")
    __invert__ = partialmethod(_op_method, "invert")

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        from .function import FunctionCall
        return FunctionCall(self, *args, **kwargs)

    def __index__(self):
        """Allow Expression object to work as index or part of slice"""
        return None

    def __iter__(self):
        """Forbiden iterating on Expression objects

        If it is happening, probably wrong usage of functions/verbs
        """
        raise TypeError(
            "An Expression object is possible to be iterable only after "
            "it's evaluated. Do you forget to evalute it or you call it in an "
            "unregistered function?"
        )

    @abstractmethod
    def __str__(self) -> str:
        """Used for stringify the whole expression"""

    @abstractmethod
    def _pipda_eval(
        self,
        data: Any,
        context: ContextBase | None = None,
    ) -> Any:
        """Evaluate the expression using given data"""


# op -> the piping symbol its reflected form uses, precomputed so the hot path
# does not build an f-string and re-index OPERATORS on every operator call.
_REVERSE_PIPING = {
    op: OPERATORS["r" + op][0] for op in OPERATORS if "r" + op in OPERATORS
}


def register_array_ufunc(func: Callable) -> Callable:
    """Register a function to be used as __array_ufunc__ on Expression"""
    Expression._pipda_array_ufunc = func  # type: ignore
    return func
