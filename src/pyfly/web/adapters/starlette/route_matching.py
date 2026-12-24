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
"""Which endpoint a request will reach, for the filters that must know before the router runs."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from starlette.requests import Request
from starlette.routing import Match


def matched_endpoints(request: Request) -> Iterator[Any]:
    """The endpoints the application's routes match for *request*, outermost first (a mounted application, then the
    route inside it). Empty when no route matches the path and the method, or outside an application."""
    scope = request.scope
    if "app" not in scope:
        return
    routes = getattr(getattr(scope["app"], "router", None), "routes", None) or []
    while routes:
        for route in routes:
            match, child = route.matches(scope)
            if match is Match.FULL:
                yield child.get("endpoint")
                scope = {**scope, **child}
                routes = getattr(route, "routes", None) or []
                break
        else:
            return
