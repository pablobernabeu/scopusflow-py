"""What scopusflow checks of pybliometrics before and after a request.

:func:`require_init` stops a search that pybliometrics would refuse because
``pybliometrics.init()`` has not been called in the session, and
:func:`read_results` reads a reply that pybliometrics' own parser gives up on.
The rest of the module tells whether a search got its answer from the API or
from pybliometrics' cache.

pybliometrics keeps an on-disk response cache of its own, apart from the
checkpoints scopusflow writes. It files every search under
``{dir}/{view}/md5(query)``, so nothing else that shapes the request (``subj``,
``date``, ``sort``) enters the key. Unless ``refresh`` is True, it answers from
an existing file without contacting the API and gives the number of cached rows
as the result size. scopusflow therefore sends ``refresh=True`` unless the
caller sends ``refresh``. When a caller does opt in to the cache, the helpers
here tell a cached answer from a fresh one, so that it can be dated by its file
and flagged.

To tell the two apart, only public methods of the search object are read. Its
private ``_mdate`` and ``_header`` would say the same more directly, but they are
pybliometrics' internals and may change in any release. :func:`read_results`
reads one private attribute, the parsed reply, only after the public ``results``
has failed.
"""

from __future__ import annotations

import math
import warnings
from datetime import datetime, timezone

from .exceptions import ScopusFlowConfigError
from .report import _stamp


def require_init() -> None:
    """Raise :class:`ScopusFlowConfigError` unless pybliometrics has been
    initialised in this Python session.

    pybliometrics 4 reads its configuration only in ``pybliometrics.init()``.
    Without that call, its first search raises 'No configuration file found',
    which sends the user looking for a file that may well exist.

    The state is read from ``pybliometrics.utils.startup.CONFIG``, the global
    that ``init()`` sets. ``pybliometrics.utils.CONFIG`` is a copy taken when
    the package was imported and stays ``None``. The startup module is reached
    through the ``pybliometrics`` package in use, so a substitute package
    without it, such as the one the offline tests install, is left alone even
    when the real startup module was loaded earlier in the process. scopusflow
    never calls ``init()`` itself. Given no key, ``init()`` can stop to ask for
    one, and given a key, it can write that key to disk.
    """
    try:
        import pybliometrics
    except ImportError:  # the caller's own import reports the missing package
        return
    startup = getattr(getattr(pybliometrics, "utils", None), "startup", None)
    if startup is None or getattr(startup, "CONFIG", None) is not None:
        return
    raise ScopusFlowConfigError(
        "pybliometrics has not been initialised in this Python session. Run "
        "`import pybliometrics; pybliometrics.init()` once before searching. It "
        f"reads your configuration at {startup.CONFIG_FILE}, or creates it and "
        "asks for your key if there is none."
    )


#: What pybliometrics' ``results`` raises on an entry it cannot read.
UNREADABLE = (LookupError, TypeError, AttributeError, ValueError)

#: The entry fields pybliometrics reads as whole numbers, with the field of its
#: ``Document`` each becomes.
_WHOLE_NUMBERS = {"citedby-count": "citedby_count", "openaccess": "openaccess"}

#: The entry fields pybliometrics reads through a method of the type given,
#: which a null, or a value of another type, does not have.
_TYPED_FIELDS = {"fund-no": str, "author-count": dict}


def _is_record(entry) -> bool:
    """Whether an entry of a search reply is a record.

    Where a page has none, the API sends one entry holding the error 'Result set
    was empty' and no identifier. The R twin tells the two apart the same way.
    """
    if not isinstance(entry, dict):
        return False
    return entry.get("error") is None or any(
        entry.get(key) is not None for key in ("eid", "dc:identifier", "prism:doi")
    )


def _readable(entry: dict) -> tuple[dict, dict]:
    """``entry`` in a form pybliometrics can read, and the ``Document`` fields
    to set back to missing once it has.

    A missing citation count or open-access code is given a number only for the
    length of the parse.
    """
    entry = dict(entry)
    missing = {}
    for key, field in _WHOLE_NUMBERS.items():
        try:
            int(entry[key])
        except (KeyError, TypeError, ValueError):
            entry[key] = 0
            missing[field] = None
    for key, kind in _TYPED_FIELDS.items():
        if not isinstance(entry.get(key), kind):
            entry.pop(key, None)
    if isinstance(entry.get("author"), dict):  # a lone author sent bare
        entry["author"] = [entry["author"]]
    return entry, missing


def read_results(search):
    """``search.results``, read again with its entries mended when
    pybliometrics cannot read them as they came.

    pybliometrics parses a harvest's entries together, so one entry it cannot
    read costs every record. The entry the API sends in place of an empty page
    is one, as is a record whose citation count is missing or null. When the
    first read fails, the former are dropped, so that the harvest comes back
    short and says so, and the latter keep their record with the count missing.
    A lone entry sent as a bare object, the form Elsevier's JSON gives a
    one-item array, is put back in a list. An error that remains is raised.
    """
    try:
        return search.results
    except UNREADABLE:
        reply = getattr(search, "_json", None)
        if not isinstance(reply, (list, dict)):
            raise
    entries = [reply] if isinstance(reply, dict) else reply
    mended = [_readable(entry) for entry in entries if _is_record(entry)]
    search._json = [entry for entry, _ in mended]
    try:
        documents = search.results or []
    finally:
        search._json = reply
    return [
        document._replace(**missing) if missing else document
        for document, (_, missing) in zip(documents, mended, strict=True)
    ]


#: How ``get_cache_file_mdate()`` renders a cache file's modification time:
#: local time, to the second.
_MDATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class _Undated:
    def __repr__(self) -> str:
        return "UNDATED"


#: What :func:`cache_hit_time` returns for an answer that may have come from
#: pybliometrics' cache but whose cache time cannot be read.
UNDATED = _Undated()


def may_use_cache(refresh) -> bool:
    """Whether pybliometrics may answer from its cache under this ``refresh``.

    Only ``True`` rules the cache out. ``False`` reads any existing file, and a
    number reads one younger than that many days. pybliometrics tells the two
    apart by type, so ``1`` counts as a number of days.
    """
    return refresh is not True


def _file_time(search):
    """The earliest and latest UTC instants the cache file's time can stand
    for, ``None`` without the getter, or :data:`UNDATED` when it cannot be
    read."""
    getter = getattr(search, "get_cache_file_mdate", None)
    if not callable(getter):
        return None
    try:
        local = datetime.strptime(getter(), _MDATE_FORMAT)
        # astimezone() reads a naive datetime as local time. In the hour the
        # clocks repeat when they go back, one rendering stands for two
        # instants and fold chooses between them. Elsewhere, the two readings
        # agree.
        readings = sorted(local.replace(fold=f).astimezone(timezone.utc) for f in (0, 1))
    except Exception:  # an unexpected rendering must never pass for a fresh answer
        return UNDATED
    return readings[0], readings[-1]


def _kept_no_headers(search) -> bool | None:
    """Whether pybliometrics kept no response headers for ``search``, as it
    does only for an answer read from its cache. ``None`` when that cannot be
    told."""
    getter = getattr(search, "get_key_remaining_quota", None)
    if not callable(getter):
        return None
    try:
        return getter() is None
    except KeyError:  # the headers were kept, without the rate-limit field
        return False
    except Exception:  # a diagnostic must never sink the search it describes
        return None


def cache_hit_time(search, t0: float):
    """When pybliometrics answered ``search`` from its cache, the time the
    cache file was written, as an aware UTC datetime.

    ``t0`` is ``time.time()`` taken just before the search object was built.
    Returns ``None`` for an answer fetched from the API, and for an object
    exposing neither getter, such as a test double. Returns :data:`UNDATED`
    when the answer may have come from the cache but its time cannot be read,
    so the caller records neither a total nor a time.

    Either of two signs marks a cached answer. pybliometrics keeps no response
    headers for an answer read from disk, so its ``get_key_remaining_quota()``
    returns ``None``, where a fresh response gives the remaining quota or
    raises ``KeyError`` for a missing header. The other sign is a cache file
    written before the search began, which cannot hold this search's answer.
    The file's time has whole seconds only, so it is compared with
    ``floor(t0)``, which a fresh response can never precede. A file written
    within that same second is caught by the headers alone. In the hour the
    clocks repeat, the later reading of the time decides, so a fresh answer is
    never taken for an hour-old file. A hit is dated by the earlier reading, so
    a record never claims a fresher search than it ran.
    """
    written = _file_time(search)
    no_headers = _kept_no_headers(search)
    if written is None and no_headers is None:
        return None
    if written is UNDATED or (written is None and no_headers):
        return UNDATED
    if written is None:
        return None
    earliest, latest = written
    if no_headers or latest.timestamp() < math.floor(t0):
        return earliest
    return None


def cached_cell_warning(cell: int, written) -> str:
    """The warning for a harvest cell that pybliometrics answered from its cache."""
    if written is UNDATED:
        return (
            f"Cell {cell} may have been served from pybliometrics' own cache, whose "
            "file time could not be read. It is left undated and without a reported "
            "total. Pass refresh=True (the default) to fetch it from the API."
        )
    return (
        f"Cell {cell} was served from pybliometrics' own cache, written "
        f"{_stamp(written)}, without a request to the API, so it is dated by that "
        "file and has no reported total. Pass refresh=True (the default) to fetch "
        "it from the API."
    )


def result_size(search, t0: float, refresh, query: str, stacklevel: int) -> int:
    """``search.get_results_size()``, with a warning when pybliometrics' cache
    may have supplied it.

    A count read from the cache is the number of rows that an earlier download
    of the same query string left there. ``stacklevel`` is the one the caller
    would give a warning of its own.
    """
    return result_size_and_time(search, t0, refresh, query, stacklevel + 1)[0]


def result_size_and_time(search, t0: float, refresh, query: str, stacklevel: int):
    """:func:`result_size`, with what :func:`cache_hit_time` found beside it.

    The second value is ``None`` for a count the API gave and the time the
    cache file was written for one that pybliometrics' cache gave, or
    :data:`UNDATED` when that time cannot be read. A caller recording when a
    count was taken can then date it by the file, as a harvest dates a cell
    served from the cache.
    """
    n = int(search.get_results_size())
    written = cache_hit_time(search, t0) if may_use_cache(refresh) else None
    if written is UNDATED:
        warnings.warn(
            f"The count for {query!r} may be the number of records in "
            "pybliometrics' own cache for that query, whose time could not be "
            "read, and not the API's total. Pass refresh=True (the default) to "
            "ask the API.",
            stacklevel=stacklevel + 1,
        )
    elif written is not None:
        warnings.warn(
            f"The count for {query!r} is the number of records in "
            f"pybliometrics' own cache for that query, written {_stamp(written)}, "
            "not the API's total. Pass refresh=True (the default) to ask the API.",
            stacklevel=stacklevel + 1,
        )
    return n, written
