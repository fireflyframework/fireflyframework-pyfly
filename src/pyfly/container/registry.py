# Copyright 2026 Firefly Software Foundation.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Service registration metadata."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from types import UnionType
from typing import Any, Union, get_args, get_origin

from pyfly.container.types import Scope, ScopeSpec


@dataclass
class Registration:
    """Metadata for a registered service."""

    impl_type: type
    scope: ScopeSpec = Scope.SINGLETON  # a built-in Scope or a custom scope name (str)
    condition: Callable[..., bool] | None = None
    instance: Any = field(default=None, repr=False)
    name: str = ""
    # Marks this the primary candidate among several beans of one interface —
    # used for @bean factories (class-level @primary uses __pyfly_primary__).
    primary: bool = False
    # A synthetic @bean return-type alias must not hide other implementations of that port.
    declared_alias: bool = field(default=False, kw_only=True)
    # Optional factory (e.g. a @bean method closure). When set it takes
    # precedence over ``impl_type.__init__`` so TRANSIENT @bean factory logic is
    # preserved on every resolution instead of being reconstructed via __init__.
    factory: Callable[[], Any] | None = field(default=None, repr=False)
    # Cached constructor injection plan — list of (param_name, resolved_type, has_default),
    # or None for a trivial ``object.__init__``. Computed once (lazily, on first create) so
    # the costly ``get_type_hints`` + ``inspect.signature`` are not re-run on every resolve.
    # ``init_plan_built`` distinguishes "not built yet" from "built, trivial (None)".
    init_plan: list[tuple[str, Any, bool]] | None = field(default=None, repr=False, compare=False)
    init_plan_built: bool = field(default=False, repr=False, compare=False)
    # Resolve to a scoped proxy instead of the scoped instance: the proxy looks the current instance
    # up on every use, so a singleton that injected it follows a refresh or a new request. Only for
    # REQUEST, SESSION and custom scopes (see pyfly.container.scoped_proxy).
    scoped_proxy: bool = False
    # The ``destroy_method`` of the @bean method that produces the bean (the method called on the
    # instance when it is destroyed, after its @pre_destroy; see pyfly.container.bean), or None for a
    # bean no @bean method produces.
    destroy_method: str | None = None

    @property
    def display_name(self) -> str:
        """Readable bean name: the explicit ``name`` if set, otherwise a
        union-safe rendering of ``impl_type``.

        A union (``X | Y``) is named after its members: it has no ``__name__``
        before Python 3.14, and ``Union``, whatever its members, from then on.
        Other typing constructs without a ``__name__`` give their members too,
        then ``str()``, so bean-name derivation never crashes.
        """
        if self.name:
            return self.name
        impl = self.impl_type
        direct = getattr(impl, "__name__", None)
        if isinstance(direct, str) and get_origin(impl) not in (Union, UnionType):
            return direct
        args = get_args(impl)
        if args:
            return " | ".join(getattr(a, "__name__", None) or str(a) for a in args)
        return str(impl)
