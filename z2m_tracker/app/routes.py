"""The POST route registry: `@post(path)` adds a function to POST_ROUTES.

Part of the app that main.py starts: it reads the state main.py builds (tracker, options and the rest).
"""

from __future__ import annotations

from collections.abc import Callable

# ------------------------------------------------------------------ POST routes
# One function per route: it gets the request's JSON body and its "ieee" (empty when it has none)
# and returns the HTTP status and the JSON to answer with.
PostRoute = Callable[[dict, str], tuple[int, dict]]
POST_ROUTES: dict[str, PostRoute] = {}


def post(path: str) -> Callable[[PostRoute], PostRoute]:
    def register(route: PostRoute) -> PostRoute:
        POST_ROUTES[path] = route
        return route

    return register
