# Piping

## How it works to detect piping

```R
data %>% verb(arg1, ..., key1=kwarg1, ...)
```

The above is a typical dplyr/tidyr data piping syntax.

The Python counterpart we expect is:

```python
data >> verb(arg1, ..., key1=kwarg1, ...)
```

To implement this, execution of the verb must be deferred by turning it into a `VerbCall` object that holds the function and its arguments. The `VerbCall` is not evaluated until data is piped in via `>>`. This detection is made possible by the [`executing`][1] package, which inspects the AST to determine whether the function call appears on the right-hand side of a pipe operator.

If an argument references a column of the data and that column will be involved in later computation, it also needs to be deferred. For example, with `dplyr` in R:

```R
data %>% mutate(z=a)
```

adds a column `z` with values from column `a`.

In Python, the equivalent is:

```python
data >> mutate(z=f.a)
```

Here `f.a` is a `Reference` object that captures the column name without immediately fetching the data.

The `Symbolic` object `f` acts as a proxy, chaining attribute/item accesses and operator expressions into a single `Expression` tree. That tree is later evaluated when data and context become available.

## Fallbacks when AST node detection fails

`pipda` detects the AST node of the verb call. If the call appears on the
right-hand side of a piping operator (`>>` by default, configurable via
`register_piping()`), it is compiled into a `VerbCall` object that awaits data.
This is *piping mode*. Otherwise, it is treated as a normal function call where
the data must be passed directly — *normal mode*.

However, the AST node is not always available. `pipda` relies on
[`executing`][1] to detect the node. There are situations where AST nodes cannot be
detected. One of the most common reasons is that the source code is not
available at runtime — for example, `pytest`'s assert rewriting,
the raw Python REPL, etc.

You can configure a fallback mode for when AST detection fails:

- `piping`: fallback to piping mode
- `normal`: fallback to normal mode
- `piping_warning`: fallback to piping mode with a warning
- `normal_warning` (default): fallback to normal mode with a warning
- `raise`: raise an error

You can also pass one of the above values as `__ast_fallback` when calling the verb.

```python
@register_verb(int, ast_fallback="normal")
def add(x, y):
    return x + y

@register_verb(int, ast_fallback="piping")
def sub(x, y):
    return x - y

@register_verb(int)
def mul(x, y):
    return x * y

# In an environment AST node cannot be detected
add(1, 2)  # 3, ok
1 >> add(2)  # TypeError, argument y missing

2 >> sub(1)  # 1, ok
sub(2, 1)  # TypeError, argument y missing

mul(1, 2, __ast_fallback="normal")  # 3
1 >> mul(2, __ast_fallback="piping")  # 3

# Change the fallback
add.ast_fallback = "piping"
1 >> add(2)  # 3, ok
add(1, 2)  # VerbCall object
```

## Using a different operator for piping

By default, `>>` is used for piping. You can also use other operators: `|`,
`//`, `@`, `%`, `&`, and `^`.

```python
from pipda import register_piping, register_verb

register_piping("|")

@register_verb(int)
def add(x, y):
    return x + y

1 | add(2)  # 3
```

## Patching the classes of other libraries

`>>` needs no patching: pandas, polars, torch and django do not define
`__rshift__`, so Python falls through to `__rrshift__` on the pipeable call by
itself. The other operators (`|`, `//`, `@`, `%`, `&`, `^`) do need it for any
class that already defines its own version, because that method would win.

The classes pipda knows about are registered the first time an operator that
needs patching is selected. You can also drive it yourself:

```python
from pipda import patch_pandas, unpatch_pandas

patch_pandas()     # patch pandas.DataFrame, Series, Index and Categorical
unpatch_pandas()   # restore exactly those, without restating the list

# the same pair exists for the optional libraries:
#   patch_torch / unpatch_torch
#   patch_django / unpatch_django
#   patch_polars / unpatch_polars
# and for your own classes:
#   patch_classes(MyClass) / unpatch_classes(MyClass)
```

Both halves of each pair read the class list from the same place, so a class
added to `patch_pandas()` is restored by `unpatch_pandas()` automatically.

```python
class MyClass:
    def __init__(self, v=1):
        self.v = v

    def transformed(self):
        return self.v * 10

    def __or__(self, other):        # already defined, and it wins
        return ("native-or", other)


@register_verb(MyClass)
def my_verb(data):
    return data.transformed()


register_piping("|")

MyClass() | my_verb()    # ('native-or', VerbCall(...))  -- __or__ won
patch_classes(MyClass)
MyClass() | my_verb()    # 10                          -- the pipe now works
unpatch_classes(MyClass)
MyClass() | my_verb()    # ('native-or', VerbCall(...))  -- restored
MyClass() | 1            # ('native-or', 1)             -- still MyClass's own
```

A class you never patched, or one you already unpatched, is a no-op rather than
an error, so cleanup paths can call `unpatch_*` unconditionally.

[1]: https://github.com/alexmojaki/executing
