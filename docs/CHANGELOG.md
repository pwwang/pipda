# Change Log

## Unreleased

- ⚡ Expression construction is 2.1-2.7x faster and reference evaluation
  1.5-1.8x faster. The hot path no longer runs a relative import on every
  attribute access or operator call, and a level-1 reference no longer recurses
  into `evaluate_expr` for its Symbolic parent, whose `_pipda_eval` just
  returns the data argument
- 🩹 Dict keys are evaluated like dict values, and `has_expr()` now reports
  them. A reference used as a key used to survive evaluation untouched while
  `has_expr()` returned False for the same dict; both were consistent with
  each other and consistently wrong. Keyword-argument names are unaffected
- ✅ Property-based tests: the bugs fixed in this repo are restated as
  properties that hold for arbitrary input, plus the implicit invariants
  (`_pipda_level` equals chain depth, `str()` is total, hashing is
  identity-based, a reference refuses a missing context, piping equals a
  direct call, evaluation never returns an Expression)

## 0.15.0

- ⚡ `is_piping()` caches its AST decision per call site, so a piping verb or
  pipeable function no longer re-runs `executing` on every call. The cache
  stores the operator node rather than a boolean, so `register_piping()`
  changes still take effect, and a stack too shallow for `sys._getframe(2)`
  now follows the configured `ast_fallback` instead of raising `ValueError`
- ✨ `unpatch_pandas()`, `unpatch_torch()`, `unpatch_django()` and
  `unpatch_polars()` — every `patch_*` helper now has its counterpart, and both
  read their class list from one private getter, so undoing a patch no longer
  means restating its class list by hand
- 🩹 Export all eight `patch_*` / `unpatch_*` helpers from the package root;
  four of them were missing from `__all__`, so `from pipda import *` dropped
  them
- 🩹 A deferred `register_func(dispatchable=...)` call now dispatches on the
  same argument types as a direct call. Modes `"kwargs"` and `"all"` used to
  resolve to a different implementation once an `Expression` argument made the
  call deferred, and `"all"` could raise `NotImplementedError`
- 🩹 A single-input ufunc of the piping operator (`np.right_shift.reduce(f)`)
  raises `IndexError` no longer; it now defers like any other expression
- 💥 `Context.PENDING` now genuinely defers instead of raising. `f.A`, `f["a"]`
  and `evaluate_expr(...)` all hand the expression back untouched, so the
  context composes with `kw_context`, with a direct `evaluate_expr` call and
  with nested calls. Before, only `VerbCall` honoured it, via a whole-call
  short-circuit; anything else that reached a pending reference raised
  `ContextError`, and a `kw_context={"x": Context.PENDING}` was unusable.
  A per-keyword `EVAL` context on a pending verb also used to be ignored
  silently, handing back expressions where values were expected
- 🩹 The lazy class-patching flush marks itself done only after it succeeds.
  A `patch_*` helper that raised left the one-shot flag already set, so every
  later operator switch skipped registration for the rest of the process and
  only a misleading "not implemented by the given backend" surfaced. A pandas
  built against a different numpy raises `ValueError` at import, which is one
  way to hit it
- 🩹 Handle `frozenset` wherever `set` was handled: an `Expression` inside one
  is now evaluated (it used to leak through, so a registered function ran
  immediately instead of deferring), and a frozenset of types is accepted by
  `register_verb` / `register_func` instead of raising `TypeError`
- 🔥 Remove `docs/requirements.txt` and `.codesandbox/Dockerfile`, both
  unreferenced since the docs moved to uv and the project left poetry
- 📝 Repair four documentation examples that did not run (a stray indent, two
  missing imports, and an omitted `kind` argument) and one documented output
- 📝 Fix four documentation links (`./backends`, `./contexts`, `./piping`)
  that pointed at no page so they resolve to `backends.md`, `contexts.md`, and
  `piping.md`
- 📝 The `docs` build now relies on `mkapi-fix>=0.1.3`, which declares API
  anchor ids in the generated Markdown, removing the local `mkdocs_hooks.py`
  workaround

## 0.14.2

- 🩹 `Operator.__getattr__` raises `AttributeError`, not `KeyError`, so
  `hasattr()` and `getattr(..., default)` work on `Operator` objects
- 🩹 `unpatch_classes()` is a no-op for a class that was never patched,
  instead of raising `KeyError`
- 🩹 `Expression.__getattr__` no longer turns dunder lookups into references,
  so `copy.copy`/`copy.deepcopy` and other protocols behave
- ✨ Export `unpatch_classes` from the package root
- 🔥 Remove a write-only `backends` dict in `register_verb`
- 📝 Rewrite the README `if_else` example: assigning into a bool Series
  raises `TypeError` on pandas 3.0
- ⚡ Import is lazy: pandas/torch/django/polars are no longer imported by
  `import pipda`, dropping it from ~231ms to ~9ms. Their classes are
  registered on the first `register_piping()` that changes the
  operator, which is the only time patching is needed
- fix: annotate the two class-level caches as ClassVar for mypy 2
- ci: bound mypy and stop the lint gate bypassing the lock

## 0.14.1

- 🩹 Patch `polars.LazyFrame` in `patch_polars()`

## 0.14.0

- ✨ Rework class patching: `patch_classes`/`unpatch_classes` replace the
  previous ad-hoc patching, and piping operators can be re-registered
- 📝 Documentation and style pass

## 0.13.2

- chore: migrate poetry to uv for dep management
- test: add fallback_normal test with ast_fallback for register_verb
- test: update assertions in piping verbcall tests to use exec for compatibility
- style: fix type annotation issues

## 0.13.1

- ✨ Add `__array_function__` to `Expression` objects

## 0.13.0

- ✨ Add Dockerfile for codesandbox
- ⬆️ Bump executing to `^2.0`
- ✨ Support python 3.12

## 0.12.0

- ⬆️ Drop support for python3.7

## 0.11.1

- 👷 Use newer CI actions
- 📝 Fix GitHub Action badges
- 🩹 Allow ast_fallback to be changed for verbs and functions

## 0.11.0

- 💥 Simplify `register_expr_array_func` and rename it to `register_array_ufunc`

## 0.10.0

- 💥 Refactor the registered borrowed from `singledispatch`
- ✨ Allow pipeable and dispatchable functions (related: pwwang/datar#148)
- 💥 Change default ast_fallback to "piping_warning" for verbs
- ✨ Allow to register multi-types at a time for dispatchable functions
- ✨ Support backends
- ✨ Allow register plain functions
- ✅ Add level test for context
- ✨ Make pipeable function work as a verb

## 0.9.0

- ✨ Allow `__array_ufunc__` to be registered on Expression by `register_expr_array_func`

## 0.8.2

- ✨ Support other numpy ufunc methods

## 0.8.1

- ✨ Allow verb to be a placeholder (without any types registered)
- ✅ Add test for numpy ufuncs to be used in verbs

## 0.8.0

- Patch classes if they have piping operator method
- Auto-register numpy ufuncs
- Bump executing to 1.1.1 to fix pwwang/datar#149

## 0.7.6

- 🐛 Fix `numpy.ndarray` as data argument for verbs
- 🚚 Rename `Expression.operator` to `Expression._pipda_operator`

## 0.7.5

- ✨ Allow function meta infor to be overwritten

## 0.7.4

- 🐛 Allow numpy.ufuncs to be registered

## 0.7.3

- ✨ Make `register` an alias of `register_verb`

## 0.7.2

- ✨ Allow registering generic verbs

## 0.7.1

- 🐛 Fix VerbCall `__str__`
- ⚡️ Make Symbolic a singleton
- 🐛 Allow general keyword arg for extra contexts
- 🧱 Always enable `ast_fallback_arg`
- 💥 Change the way verbs used as funcs
- 🩹 Allow func passed directly to register_verb

## 0.7.0

- ♻️ Refactor to decrease complexity

## 0.6.0

- 📌 Pin versions of dependencies

## 0.5.9

- 🚑 Fix ImproperUseError of varname for Symbolic
- 📝 Pin deps for docs

## 0.5.8

- 🐛 Fix `f >> verb(...)` as argument of another verb in assume_all_piping mode

## 0.5.7

- 🐛 Fix `f.x.mean()` evaluation in all-piping mode

## 0.5.6

- 🚑 Fix context meta not recovered when error

## 0.5.5

- 🚑 Fix stringify slice when it appears as ref of a `ReferenceItem` object

## 0.5.4

- ✨ Add `with_meta()` for context to evaluate expr temporarily

## 0.5.3

- 🚑 Fix operator func lookup for `Operator`
- 🩹 Don't stringify the Symbolic object

  ```python
  f.a
  # previously: "f.a", now: "a"
  f['a']
  # previously: "f[a]", now: "a"
  f.a['b']
  # previously: "f.a[b]", now: "a[b]"
  mean(f.a)
  # previously: "mean(f.a)", now: "mean(a)"
  f.a + 1
  # previously: "f.a + 1", now: "a + 1"
  ```

## 0.5.2

- Add `level` argument to context.getitem()/getattr() so that the expression level can be used in evaluation;
- Add `eval_symbolic()` to context to allow evaluate Symbolic objects in different ways.

## 0.5.1

- Remove abstract property `name` from contexts (`name` is no longer a required property to subclass `ContextBase`)
- Allow meta data of context to be passed down

  ```python
  from pipda import Symbolic, register_func, register_verb, evaluate_expr
  from pipda.context import Context, ContextEval

  f = Symbolic()

  @register_func(None, context=Context.SELECT)
  def wrapper(x):
    return x

  @register_func(None, context=Context.EVAL)
  def times_meta(x, _context=None):
    return x * _context.meta["val"]

  @register_verb(dict, context=ContextEval({"val": 10}))
  def add(x, y):
    return x["a"] + y

  # metadata passed down to times_meta
  {"a": 1} >> add(wrapper(use_meta(f["a"])))
  # 12
  ```

## 0.5.0

- Stringify `Expression` objects reasonably

  ```python
  f.a -> "f.a"
  f['a'] -> "f[a]"
  mean(f.a) -> "mean(f.a)"
  f.a + 1 -> "f.a + 1"
  ```

- Deprecate `DirectRefAttr` and `DirectRefItem`. Use `ref._pipda_level` instead.

  ```python
  f -> f._pipda_level == 0
  f.a -> f._pipda_level == 1
  f.a.b -> f._pipda_level == 2
  ```

- Housekeeping: Use `flake8` instead of `pylint` for linting.

## 0.4.5

- Add `CallingEnvs.REGULAR`

## 0.4.4

- Add `options` and `options_context`.
- Move `warn_astnode_failure` to options
- Add `assume_all_piping` mode

## 0.4.3

- Avoid raising exception for `varname()` to get the name of `Symbolic` object.

## 0.4.2

- Make Function property private thus accessiable to `getattr()` (otherwise returns an `Expression` object)
- Give better repr for Function when func is an Expression object.

## 0.4.1

- Fix `getattr()` failure for operator-connected expressions (pwwang/datar#38)

## 0.4.0

- Improve calling rules for verbs, data functions and non-data functions
- Remove `evaluate_args()` and `evaluate_kwargs()`, use `evaluate_expr()` instead

## 0.3.0

Added:

- Add a better regular calling strategy and warn for ambiguity
- Support #11

Breaking changes:

- Rename `register_piping_sign` to `register_piping`

## 0.2.9

- Avoid func of Function object to be re-evaluated (fixing datar#14)

## 0.2.8

- Add `is_direct` argument to context getitem/getattr to tell if the reference is a direct reference.

## 0.2.7

- Allow `Reference objects` to be functions (callable)

## 0.2.6

- Let `Symbolic.__getitem__` return `DirectRefItem` instead of `ReferenceItem`

## 0.2.5

- Allow custom evaluation for objects in verb arguments.

## 0.2.4

- Allow extra attributes to be registered together with funcs/verbs

## 0.1.6

- Allow to register different context for different types
- Allow verb to be used as argument of a verb
