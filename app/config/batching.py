"""Long lists that load in batches as the user scrolls (UI_RULES §picture cards: infinite scroll).

A view slices its rows with `window` (or `paged`); the React list asks for the next slice with `?offset=`. A junk or
negative offset starts at the first batch.
"""

from collections.abc import Callable
from dataclasses import dataclass

from django.http import HttpRequest

LIST_BATCH = 60  # a multiple of 12 so card rows stay full at 1-4 columns


@dataclass
class Batch[T]:
    shown: list[T]
    offset: int  # 0 for the first batch
    next_query: str  # the query string of the next batch; "" when this is the last one


def window_at[T](items: list[T], offset: int, size: int | None = None) -> tuple[list[T], bool]:
    """The slice of `items` that starts at `offset`, and whether more items follow it. Needs no request: the API
    passes the offset it read from its own query string."""
    size = size or LIST_BATCH  # read at call time so tests can shrink the batch
    return items[offset : offset + size], offset + size < len(items)


def batch_at[T](items: list[T], offset: int, size: int | None = None) -> Batch[T]:
    """The batch of `items` that starts at `offset`, as a Batch that needs no request. `next_query` is
    «offset=<next>» when more items follow, else "" (the request-aware `window` adds the request's other parameters).
    The slice is the one window_at gives."""
    size = size or LIST_BATCH  # read at call time so tests can shrink the batch
    shown, more = window_at(items, offset, size)
    return Batch(shown, offset, f"offset={offset + size}" if more else "")


def window[T](request: HttpRequest, items: list[T], size: int | None = None) -> Batch[T]:
    size = size or LIST_BATCH  # read at call time so tests can shrink the batch
    raw = request.GET.get("offset", "")
    offset = int(raw) if raw.isdecimal() and len(raw) <= 18 else 0  # isdigit() accepts «²», int() does not
    batch = batch_at(items, offset, size)
    next_query = ""
    if batch.next_query:
        params = request.GET.copy()
        params["offset"] = str(offset + size)
        next_query = params.urlencode()
    return Batch(batch.shown, offset, next_query)


def paged[T](
    request: HttpRequest, fetch: Callable[[int, int], tuple[list[T], bool]], size: int | None = None
) -> Batch[T]:
    """Like `window`, for a list the database slices itself: `fetch(offset, size)` returns that slice and whether
    more rows follow it, so the full list is never built (a register of thousands of rows)."""
    size = size or LIST_BATCH
    raw = request.GET.get("offset", "")
    offset = int(raw) if raw.isdecimal() and len(raw) <= 18 else 0  # isdigit() accepts «²», int() does not
    shown, more = fetch(offset, size)
    next_query = ""
    if more:
        params = request.GET.copy()
        params["offset"] = str(offset + size)
        next_query = params.urlencode()
    return Batch(shown, offset, next_query)
