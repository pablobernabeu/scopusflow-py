"""Retrieve abstracts in batches, giving a failed identifier a row of NA
unless the API refuses access."""

from __future__ import annotations

import logging
import numbers
import pickle
import time
import warnings
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from ._pyb import UNDATED, _kept_no_headers, cache_hit_time, may_use_cache, require_init
from .exceptions import ScopusFlowForbiddenError, ScopusFlowQuotaWarning
from .fetch import _atomic_write, _unwritable_warning, _writable_cache
from .records import _citations, _scopus_id

#: Per-identifier progress is emitted on this logger; see fetch.py.
logger = logging.getLogger("scopusflow")

#: The stable column schema for retrieved abstracts.
ABSTRACT_COLUMNS = [
    "scopus_id", "doi", "title", "abstract",
    "publication", "date", "year", "citations",
]

#: Map the user-facing ``by`` argument to a pybliometrics ``id_type``.
_ID_TYPES = {"doi": "doi", "eid": "eid", "scopus_id": "scopus_id"}

#: Values accepted by ``include``.
_KNOWN_INCLUDE = {"references", "keywords", "index_terms"}

#: The extra column each ``include`` value adds, in the order the columns take
#: after :data:`ABSTRACT_COLUMNS`, as in the R twin.
_INCLUDE_COLUMNS = {"keywords": "authkeywords", "index_terms": "idxterms",
                    "references": "references"}

#: Abstract Retrieval views that carry a bibliography.
_VIEWS_WITH_REFERENCES = {"FULL", "REF"}

#: The key under which a row keeps the number of references its document
#: reports, beside the columns.
_REFERENCE_COUNT = "refcount"

#: The prefix Scopus' own ``dc:identifier`` puts before a Scopus ID.
_SCOPUS_ID_PREFIX = "SCOPUS_ID:"

#: How many offending positions an error message lists before summarising.
_POSITIONS_SHOWN = 10


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _is_whole_number(value) -> bool:
    # bool is an Integral too, but True is no identifier.
    return isinstance(value, numbers.Integral) and not isinstance(value, (bool, np.bool_))


def _is_missing_identifier(value) -> bool:
    """Whether ``value`` stands for no identifier: ``None``, a pandas or NumPy
    missing value, or a string with nothing but whitespace."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):  # a container, which is no identifier either
        return False


def _positions(positions: list[int]) -> str:
    shown = ", ".join(str(p) for p in positions[:_POSITIONS_SHOWN])
    more = len(positions) - _POSITIONS_SHOWN
    word = "position" if len(positions) == 1 else "positions"
    return f"{word} {shown}" + (f" and {more} more" if more > 0 else "")


def _clean_ids(ids, by: str) -> list[str]:
    """Check ``ids`` before any request and return them as clean strings.

    The refusal of a missing or blank identifier, the trimming and the
    dropping of the ``SCOPUS_ID:`` prefix follow the R twin's
    ``scopus_abstract()`` (R/abstract.R). The R twin takes only a non-empty
    character vector, so it refuses two inputs this twin accepts: whole
    numbers, and an empty sequence, which here yields no identifiers. A
    missing identifier would otherwise reach pybliometrics, which requests
    ``None`` as the DOI ``"None"``, and with ``cache_dir`` it stopped the batch
    part-way on every resume. Whitespace is trimmed, and the ``SCOPUS_ID:``
    prefix is dropped when ``by="scopus_id"``. Whole numbers, the form a numeric
    column of Scopus IDs takes, are written as text.
    """
    if isinstance(ids, str) or _is_whole_number(ids):
        ids = [ids]
    elif isinstance(ids, (bytes, bytearray, memoryview)):
        # A bytes object is a Sequence of whole numbers, so it would otherwise
        # pass as one identifier per byte, each sent as its own request.
        raise TypeError(
            f"ids must be text, not {type(ids).__name__}. Decode it first."
        )
    elif isinstance(ids, (pd.Series, pd.Index, np.ndarray, Sequence)):
        ids = list(ids)
    else:
        raise TypeError(
            "ids must be one identifier, or a list, tuple or pandas Series of "
            f"identifiers, not {type(ids).__name__}."
        )

    clean, missing, wrong = [], [], []
    for position, value in enumerate(ids):
        if isinstance(value, str):
            text = value.strip()
        elif _is_whole_number(value):
            text = str(int(value))
        elif _is_missing_identifier(value):
            missing.append(position)
            continue
        else:
            wrong.append(position)
            continue
        if by == "scopus_id" and text.startswith(_SCOPUS_ID_PREFIX):
            text = text[len(_SCOPUS_ID_PREFIX):].strip()
        if not text:
            missing.append(position)
            continue
        clean.append(text)

    if wrong:
        raise TypeError(
            f"ids holds a value that is neither text nor a whole number at "
            f"{_positions(wrong)} (counting from 0). A float is refused even "
            "when it is whole, so convert a column of Scopus IDs read as floats "
            "to text or to integers first."
        )
    if missing:
        raise ValueError(
            f"ids holds a missing or blank identifier at {_positions(missing)} "
            "(counting from 0). Drop those records before calling "
            "scopus_abstract(), or call corpus(), which drops records without an "
            "identifier and says how many it dropped."
        )
    return clean


def _references_frame(refs) -> pd.DataFrame:
    """Normalise pybliometrics' own ``Reference`` namedtuples into a DataFrame,
    one row per cited work, keeping pybliometrics' full native field set."""
    from pybliometrics.scopus import Reference

    if not refs:
        return pd.DataFrame(columns=list(Reference._fields))
    return pd.DataFrame([r._asdict() for r in refs])


def _keywords(obj, ident: str | None, attribute: str = "authkeywords",
              what: str = "author keywords") -> str | object:
    """The keywords pybliometrics reads into ``attribute``, joined with
    ``"; "``, or ``NA``.

    pybliometrics 4.4.1 raises ``KeyError: '$'`` when Scopus sends an
    author-keyword entry that holds only its attribute (pybliometrics issue
    436), and its ``idxterms`` does the same for an index term without text.
    The keywords are then left ``NA`` with a warning, so the title, abstract
    and references already retrieved for the document are kept. From
    pybliometrics 4.5, an author keyword without text is dropped and the rest
    kept, while an index term without text still leaves the index keywords
    ``NA``. The R twin reads the response itself and drops such an entry,
    keeping the others.
    """
    try:
        kw = _get(obj, attribute)
        return "; ".join(kw) if kw else pd.NA
    except (KeyError, TypeError, AttributeError) as exc:
        name = ident or _get(obj, "doi") or _get(obj, "eid") or "a document"
        warnings.warn(
            f"The {what} of {name!r} could not be read "
            f"({type(exc).__name__}: {exc}), so they are left NA and the rest of "
            "the record is kept.",
            stacklevel=4,
        )
        return pd.NA


def _abstract_row(obj, include: tuple[str, ...] = (), ident: str | None = None) -> dict:
    """Normalise a single ``AbstractRetrieval``-like object (or dict) into the
    stable :data:`ABSTRACT_COLUMNS` mapping, offline. When ``"references"``
    is included, a mismatch between the number of references returned and
    the document's own reported ``refcount`` gives a warning, since the list
    may be an incomplete page of the bibliography. The row then keeps that
    count beside its columns (see :func:`_warn_references`). ``ident``,
    the identifier the document was requested by, names it in warnings."""
    date = _get(obj, "coverDate")
    head = str(date)[:4] if date else ""
    year = int(head) if head.isdigit() else pd.NA
    row = {
        # Shared with to_records() so a missing identifier or citation count is
        # spelled the same way on both retrieval paths.
        "scopus_id": _scopus_id(_get(obj, "eid")),
        "doi": _get(obj, "doi"),
        "title": _get(obj, "title"),
        "abstract": _get(obj, "description"),
        "publication": _get(obj, "publicationName"),
        "date": date,
        "year": year,
        "citations": _citations(_get(obj, "citedby_count")),
    }
    if "keywords" in include:
        row["authkeywords"] = _keywords(obj, ident)
    if "index_terms" in include:
        row["idxterms"] = _keywords(obj, ident, "idxterms", "index keywords")
    if "references" in include:
        row["references"] = _references_frame(_get(obj, "references"))
        # Not a column, so it stays out of the result. It travels on the row
        # into its checkpoint, so that a resume can compare the list with it
        # again.
        row[_REFERENCE_COUNT] = _reference_count(obj)
        _warn_references(
            row, _get(obj, "doi") or ident or _get(obj, "eid") or "this document",
            stacklevel=3,
        )
    return row


def _reference_count(obj) -> int | None:
    """How many references the document reports, or ``None`` when it reports
    none that can be read as a number."""
    refcount = _get(obj, "refcount")
    try:
        return int(refcount) if refcount not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _warn_references(row: dict, name: str, stacklevel: int,
                     checkpoint: Path | None = None) -> None:
    """Warn when the reference list of ``row`` differs in length from the count
    its document reports.

    ``checkpoint`` is the file a resumed row was served from. A row whose
    checkpoint recorded no count is not judged.
    """
    expected = row.get(_REFERENCE_COUNT)
    references = row.get("references")
    n = 0 if references is None else len(references)
    if expected is None or n == expected:
        return
    text = (
        f"{n} reference(s) returned for {name}, which reports "
        f"refcount={expected}; the list may be an incomplete page "
        "rather than the whole bibliography."
    )
    if checkpoint is not None:
        text += (
            f" The row was served from the checkpoint {checkpoint}. Delete that "
            "file to retrieve the identifier again."
        )
    warnings.warn(text, stacklevel=stacklevel)


def _na_row(columns: list[str], id_column: str, ident: str, include: tuple[str, ...]) -> dict:
    """The all-NA row of an identifier not retrieved, which still records it."""
    row = {col: pd.NA for col in columns}
    row[id_column] = ident
    if "references" in include:
        row["references"] = _references_frame(None)
    return row


def _quota_warning(at: str, not_retrieved: int, quota: dict | None) -> str:
    """The message of the one warning a spent quota raises. It follows the R
    twin's ``scopus_warning_quota_exceeded``. pybliometrics' Scopus429Error
    carries no reset time, so the time is given only when an earlier
    retrieval in the batch reported it. pybliometrics formats that time in
    the machine's local time zone (``get_key_reset_time()``), where the R
    twin gives UTC, so the message says which it is."""
    count = (
        "1 identifier was" if not_retrieved == 1
        else f"{not_retrieved} identifiers were"
    )
    reset = (quota or {}).get("reset")
    when = (
        f"An earlier retrieval in this batch gave the reset time as {reset} "
        "(local time)."
        if reset else
        "Elsevier resets a key's quota every seven days."
    )
    return (
        "The Scopus API key's weekly quota ran out (pybliometrics' Scopus429Error, "
        f"raised once every configured key was refused) at {at!r}, so no further "
        f"request was made, and {count} not retrieved and given a row of NA. "
        f"{when} The rows already retrieved are kept. The NA rows are not "
        "checkpointed, so a run after the reset with cache_dir set requests only "
        "the identifiers still missing."
    )


def _served_from_cache(ab, t0: float, refresh) -> bool:
    """Whether pybliometrics answered this retrieval from its own cache, so
    that no request was sent.

    Read with the helpers the searches use (see ``_pyb``). A cache file that
    predates the call, or a response with no headers kept, marks a cached
    answer. When the file's time cannot be read, the missing headers alone
    decide. An object exposing neither getter, such as a test double, counts
    as fetched.
    """
    if not may_use_cache(refresh):
        return False
    written = cache_hit_time(ab, t0)
    if written is UNDATED:
        return bool(_kept_no_headers(ab))
    return written is not None


def _safe_filename(ident: str) -> str:
    """A filesystem-safe cache key, in which every character but a letter or a
    digit becomes ``"_"``, so the result stays readable, unlike a hash. The
    mapping loses information, so two identifiers can map to the same
    checkpoint file, as ``"10.1/a.b"`` and ``"10.1/a-b"`` do. The resume path
    in :func:`scopus_abstract` does not check which identifier a checkpoint
    holds, so two such identifiers should not share a ``cache_dir``."""
    return "".join(c if c.isalnum() else "_" for c in ident)


def _abstract_cache_name(view: str, include: tuple[str, ...], ident: str) -> str:
    """The per-identifier checkpoint filename. Both ``view`` and ``include``
    are part of the key, since both change what a row carries. A resumed run
    with a different ``include`` must fetch the row again, since the cached
    row would lack fields."""
    incl = "-".join(sorted(include)) if include else "plain"
    return f"id-{view}-{incl}-{_safe_filename(ident)}.pkl"


def _find_abstract_checkpoint(
    cache: Path, view: str, include: tuple[str, ...], ident: str
) -> Path | None:
    candidate = cache / _abstract_cache_name(view, include, ident)
    return candidate if candidate.exists() else None


def _write_abstract_checkpoint(
    row: dict, cache: Path, view: str, include: tuple[str, ...], ident: str
) -> None:
    # Pickled, where fetch_plan()'s per-cell checkpoints use parquet or CSV: a row
    # here can carry a nested DataFrame in its "references" entry, which
    # parquet and csv cannot hold in a single cell but pickle handles
    # directly, the same way the R package's per-identifier cache relies on
    # RDS to hold an R list-column.
    #
    # Written through the same atomic route as the per-cell checkpoints, and
    # for the same reason: an interrupted run must leave either the previous
    # checkpoint or none at all, never a half-written one that every later
    # resume of this identifier then fails on.
    _atomic_write(
        lambda path: path.write_bytes(pickle.dumps(row)),
        cache / _abstract_cache_name(view, include, ident),
    )


def _read_abstract_checkpoint(path: Path) -> dict | None:
    """Unpickle a per-identifier checkpoint, or return ``None`` if it is damaged.

    Mirrors ``scopus_read_checkpoint()`` in the R twin: a checkpoint that cannot
    be read back is a cache miss and never a fatal error, so an interrupted
    run costs one retrieval and does not block every later resume.
    """
    try:
        with open(path, "rb") as handle:
            return pickle.load(handle)
    except Exception:
        return None


def scopus_abstract(
    ids,
    by: str = "doi",
    view: str = "META_ABS",
    include: str | tuple[str, ...] = (),
    cache_dir: str | None = None,
    resume: bool = True,
    **kwargs,
) -> pd.DataFrame:
    """Retrieve abstracts for one or many identifiers, giving a failed one a
    row of NA unless the API refuses access.

    ``ids`` is one identifier, or a list, tuple or pandas Series of them.
    They are checked before any request. A missing or blank
    identifier raises ``ValueError`` naming its position, counting from 0.
    [`corpus`][scopusflow.corpus.corpus] drops such records itself. Surrounding
    whitespace is trimmed, and the ``SCOPUS_ID:`` prefix is dropped when
    ``by="scopus_id"``. Whole numbers are sent as text. Any other value,
    a float or bytes among them, raises ``TypeError``.

    ``by`` selects the lookup type (``"doi"``, ``"eid"`` or ``"scopus_id"``).
    An identifier that fails gives a warning and an all-NA row that still
    records the identifier. A 403 and a spent weekly quota are handled as
    described below. ``view`` defaults to ``"META_ABS"``
    (pybliometrics' own default), which carries the abstract text. The smaller
    ``"META"`` view omits it and leaves the ``abstract`` column empty. Left
    empty, ``include`` adds no column, so the frame holds the
    [`ABSTRACT_COLUMNS`][scopusflow.abstract.ABSTRACT_COLUMNS] alone.

    ``include`` names extra fields to retrieve in the same request: any of
    ``"references"``, ``"keywords"`` (the author keywords) and ``"index_terms"``
    (the index keywords Scopus assigns). One name can be given as a string, as
    in ``include="references"``, and several as a tuple or list. "references"
    needs Abstract Retrieval's "FULL" or "REF" view, and "keywords" needs the
    "FULL" view, since the other views carry no author keywords. "index_terms"
    needs "FULL" as well. Any other combination raises ``ValueError`` before a
    request. Both views are an entitlement separate from ordinary abstract
    access and from Scopus Search access. Elsevier's documentation says that
    some fields, such as the index keywords, are available only on request,
    even when the view itself is accessible. ``"FULL"`` returns the whole
    bibliography in one request. ``"REF"`` serves it about 40 references per
    request, and pybliometrics pages REF itself, following the view's
    ``startref`` parameter until the list is complete, so a document with N
    references costs ``ceil(N / 40)`` requests under ``"REF"``. ``"FULL"`` is
    therefore the cheaper view when your entitlement allows it. A mismatch
    between the number of references returned and the document's own reported
    reference count (``refcount``) gives a warning, since the list may then be
    incomplete. The row gives it again whenever it is served from its
    checkpoint, naming the file to delete to retrieve the identifier again.

    When ``"keywords"`` is included, an ``authkeywords`` column is added. It
    holds the document's author keywords, joined with ``"; "``, or ``NA``
    when the document has none or the API leaves the field out for the key's
    entitlement. In this package's development, a live and otherwise fully
    entitled key received no author keywords for documents that carry them in
    Scopus itself. An all-``NA`` column is therefore more likely an
    entitlement gap, worth raising with your Scopus or Elsevier account
    contact, than absent data. A keyword entry that
    pybliometrics cannot parse (its 4.4.1 release raises ``KeyError`` on an
    entry without text) leaves that document's keywords ``NA`` with a
    warning, and the rest of its row is kept. From pybliometrics 4.5, an
    author keyword without text is dropped and the document's other keywords
    are kept.

    When ``"index_terms"`` is included, an ``idxterms`` column is added after
    any ``authkeywords``. It holds the document's index keywords, read from
    pybliometrics' ``idxterms`` and joined with ``"; "``, or ``NA`` when the
    response carries none. Authors choose their own keywords, whereas Scopus
    chooses the index keywords and standardises them to vocabularies derived
    from thesauri Elsevier owns or licenses, with synonyms, spellings and
    plurals brought together. The two kinds therefore give different keyword
    co-occurrence results, and a study should say which it used. Elsevier's
    guide lists index keywords in the ``"FULL"`` view as not available by
    default, so whether they arrive depends on the key's entitlement as well.
    In this package's development, they arrived on the same key whose author
    keywords came back empty. An index term pybliometrics cannot parse (its
    4.4.1 release raises ``KeyError`` on one without text, as 4.5 still does)
    leaves that document's index keywords ``NA`` with a warning, and the rest
    of its row is kept.

    When ``"references"`` is included, a ``references`` column is added: one
    DataFrame per document (one row per cited work), with pybliometrics' own
    reference fields (``position``, ``id``, ``doi``, ``title``, ``authors``,
    ``authors_auid``, ``authors_affiliationid``, ``sourcetitle``,
    ``publicationyear``, ``coverDate``, ``volume``, ``issue``, ``first``,
    ``last``, ``citedbycount``, ``type``, ``text``, ``fulltext``). A document
    with no resolvable references yields a zero-row DataFrame, so the column
    can always be unnested.

    ``cache_dir`` and ``resume`` checkpoint per identifier, as
    [`fetch_plan`][scopusflow.fetch.fetch_plan] checkpoints per cell, pickled
    rather than written as parquet or CSV, since a row here can carry a nested
    DataFrame. Only a successful retrieval is checkpointed. A failed identifier
    still gives its NA row, with a warning, in the returned frame, but it is
    retried on the next resumed run and never read back as data. Set them
    whenever ``include`` is used. Abstract Retrieval draws on its own weekly
    quota, which is smaller than the Search API's, and every identifier costs
    its own request, so running an interrupted batch again without a cache
    spends the same quota twice. ``resume=False`` reads no checkpoint and
    retrieves every identifier again, overwriting the checkpoint of each
    identifier retrieved successfully. Distinct identifiers can share a
    checkpoint file, as ``"10.1/a.b"`` and ``"10.1/a-b"`` do, and ``resume``
    does not check which identifier a checkpoint holds, so such a pair should
    not share a ``cache_dir``. A ``cache_dir`` that cannot be written raises
    ``ValueError`` before any request. A checkpoint that cannot be written all
    the same gives a warning, and the row is kept in the result, as in
    [`fetch_plan`][scopusflow.fetch.fetch_plan]. pybliometrics' own response
    cache on disk, set through its ``refresh`` parameter and keyed by identifier
    and view under its configured cache directory, already avoids a second
    request for one identifier across script runs. The checkpoints serve another
    purpose: they record the progress of a batch of many identifiers, so that it
    can resume. Further keyword arguments, ``refresh`` among them, go to
    pybliometrics' ``AbstractRetrieval``.

    The number of Abstract Retrieval requests made, and the most recently parsed
    remaining-quota figure (from pybliometrics' ``get_key_remaining_quota()``),
    are attached as ``result.attrs["n_requests"]`` and
    ``result.attrs["quota"]``, since every record costs a request of its own,
    where one search request returns up to 200 records. ``n_requests`` counts
    each document once, however many REF pages pybliometrics requested for it,
    so it is a count of documents fetched. A failed retrieval counts once, since
    the API has usually answered it with an error. A row read from a
    ``cache_dir`` checkpoint sent no request and is not counted. Nor is a row
    pybliometrics answered from its own cache, recognised by a cache file older
    than the call or by a response with no headers kept. Such a row's
    ``citations`` and other fields date from when that cache file was written.
    Pass ``refresh=True``, and ``resume=False`` when ``cache_dir`` is set, to
    fetch every identifier from the API.

    A 403, which most often means that the key's entitlement does not cover
    the requested view or field, raises
    [`ScopusFlowForbiddenError`][scopusflow.exceptions.ScopusFlowForbiddenError]
    and stops the batch at once, naming the view and the identifier.
    Entitlement is a property of the account, so the request would fail for
    every remaining identifier too.

    A spent weekly quota stops the requests too, but returns what the batch
    holds, since it usually arrives part-way through. pybliometrics raises
    ``Scopus429Error`` once every configured key has been refused. The rows
    already retrieved are kept, and each identifier not retrieved gets an NA
    row that is not checkpointed. One
    [`ScopusFlowQuotaWarning`][scopusflow.exceptions.ScopusFlowQuotaWarning]
    names the identifier reached and how many were not retrieved. A checkpoint
    in ``cache_dir`` is still read after the stop.

    Raises [`ScopusFlowConfigError`][scopusflow.exceptions.ScopusFlowConfigError]
    before any request when ``pybliometrics.init()`` has not been called in the
    session. An identifier served from its checkpoint sends no request, so a
    batch resumed wholly from checkpoints runs without ``init()``.
    """
    if by not in _ID_TYPES:
        raise ValueError("by must be one of 'doi', 'eid', 'scopus_id'.")
    include = (include,) if isinstance(include, str) else tuple(include or ())
    if not set(include) <= _KNOWN_INCLUDE:
        raise ValueError(
            "include must name only 'references', 'keywords' and 'index_terms'."
        )
    if "references" in include and view not in _VIEWS_WITH_REFERENCES:
        raise ValueError('include="references" needs view="FULL" or view="REF".')
    # The REF response carries no author keywords and META/META_ABS none
    # either, so accepting them would only give a silently all-NA column.
    if "keywords" in include and view != "FULL":
        raise ValueError('include="keywords" needs view="FULL".')
    # Index keywords come only with FULL too (Scopus API Guide, V1, p. 29).
    if "index_terms" in include and view != "FULL":
        raise ValueError('include="index_terms" needs view="FULL".')
    id_type = _ID_TYPES[by]
    id_column = "doi" if by == "doi" else "scopus_id"

    ids = _clean_ids(ids, by)

    columns = [
        *ABSTRACT_COLUMNS,
        *(column for name, column in _INCLUDE_COLUMNS.items() if name in include),
    ]

    cache = _writable_cache(cache_dir)

    # Resolve the dependency once: a missing pybliometrics is a setup error and
    # must be raised in its own right, where masquerading as every id failing
    # to retrieve would hide the account-level cause.
    from pybliometrics.scopus import AbstractRetrieval  # lazy; needs a key
    try:
        # A separate, defensive import: pybliometrics.exception is an internal
        # module, outside pybliometrics.scopus's own public surface, so a
        # minimal test double or an unexpected future reorganisation should
        # degrade to generic exception handling below, which stops it breaking
        # every call to this function.
        from pybliometrics.exception import Scopus403Error
    except ImportError:
        class Scopus403Error(Exception):  # never actually raised; see above
            pass
    try:
        # Imported apart from Scopus403Error, so that a module carrying only
        # one of the two still has the other caught.
        from pybliometrics.exception import Scopus429Error
    except ImportError:
        class Scopus429Error(Exception):  # never actually raised; see above
            pass

    n_requests = 0
    quota = None
    rows = []
    # The identifier at which the quota ran out, and how many identifiers were
    # left without a row from the API from then on.
    quota_spent_at = None
    not_retrieved = 0
    for i, ident in enumerate(ids, start=1):
        checkpoint = (
            _find_abstract_checkpoint(cache, view, include, ident)
            if cache is not None else None
        )
        if checkpoint is not None and resume:
            cached = _read_abstract_checkpoint(checkpoint)
            if cached is None:
                warnings.warn(
                    f"The checkpoint {checkpoint} could not be read back, so it "
                    "was discarded and the identifier retrieved again. An "
                    "interrupted run can leave a checkpoint half-written.",
                    UserWarning,
                    stacklevel=2,
                )
            else:
                logger.info("%d/%d: %s loaded from cache.", i, len(ids), ident)
                # As short on every resume as when it was retrieved, so it
                # says so again.
                doi = cached.get("doi")
                _warn_references(
                    cached, ident if _is_missing_identifier(doi) else doi,
                    stacklevel=3, checkpoint=checkpoint,
                )
                rows.append(cached)
                continue

        if quota_spent_at is not None:
            # No request after the quota ran out. Checkpoints above are still
            # read, since they cost nothing, and the NA row is not
            # checkpointed, so a run after the reset retrieves the identifier.
            not_retrieved += 1
            rows.append(_na_row(columns, id_column, ident, include))
            continue

        logger.info("Retrieving %d/%d: %s", i, len(ids), ident)
        # Checked before the first request, outside the per-identifier handler
        # below: an uninitialised pybliometrics would fail every identifier in
        # turn, each failure warned about as if that identifier alone were at
        # fault. An identifier served from its checkpoint sends no request, so
        # a batch resumed wholly from checkpoints needs no init().
        require_init()
        # Each identifier adds to n_requests exactly once, and only when a
        # request went out, so a step that fails after the response arrived
        # does not count the same request twice. A failed construction counts
        # as one: the API has usually answered it with an error.
        ab = None
        t0 = time.time()
        try:
            ab = AbstractRetrieval(ident, id_type=id_type, view=view, **kwargs)
            if _served_from_cache(ab, t0, kwargs.get("refresh", False)):
                logger.info("%d/%d: %s read from pybliometrics' cache.", i, len(ids), ident)
            else:
                n_requests += 1
            # Optional: an object without these methods (a plain dict, or a
            # minimal stand-in) simply reports no quota, and does not fail
            # the whole retrieval over a metadata nicety. Both lookups are
            # guarded, since an object carrying only the first would otherwise
            # fail here after a successful retrieval and record an NA row.
            get_quota = getattr(ab, "get_key_remaining_quota", None)
            get_reset = getattr(ab, "get_key_reset_time", None)
            remaining = get_quota() if callable(get_quota) else None
            if remaining is not None:
                reset = get_reset() if callable(get_reset) else None
                quota = {"remaining": remaining, "reset": reset}
            row = _abstract_row(ab, include=include, ident=ident)
        except Scopus403Error as exc:
            n_requests += 1
            remaining_ids = len(ids) - i
            # The FULL/REF alternative is only sensible advice when the failed
            # view was one of the two reference-carrying views; a 403 on a
            # plain META/META_ABS retrieval is an ordinary entitlement gap.
            alternative = (
                ' or, if you have not already, try the other of "FULL"/"REF"'
                if view in _VIEWS_WITH_REFERENCES else ""
            )
            raise ScopusFlowForbiddenError(
                f'Abstract Retrieval refused view="{view}" (HTTP 403) for {ident!r}. '
                "This usually means your Scopus API key's entitlement does not cover "
                "the requested view or field; contact your Scopus/Elsevier account "
                f"holder or institutional administrator to request access{alternative}. "
                "Stopping rather "
                f"than repeating the same failure for the remaining {remaining_ids} "
                "identifier(s) (this entitlement is an account-level property, not a "
                "per-document one, so it will not succeed on retry)."
            ) from exc
        except Scopus429Error:
            # pybliometrics raises this only once every configured key has
            # been refused, and documents it as a depleted weekly quota, so no
            # later identifier could succeed until the reset. The batch stops
            # requesting but keeps its rows: unlike a 403, a spent quota
            # usually arrives part-way through, and raising would discard the
            # rows already paid for when cache_dir is not set.
            if ab is None:
                n_requests += 1
            quota_spent_at = ident
            not_retrieved += 1
            rows.append(_na_row(columns, id_column, ident, include))
            continue
        except Exception:  # one bad id must not sink the batch
            if ab is None:  # a response that arrived was counted above
                n_requests += 1
            warnings.warn(
                f"Could not retrieve abstract for {ident!r}; recording NA row.",
                stacklevel=2,
            )
            # Never checkpointed: a timeout or a 5xx may pass, and a persisted
            # NA row would be read back as data on every later resume. The
            # identifier is retried instead, at the cost of one request.
            rows.append(_na_row(columns, id_column, ident, include))
            continue

        if cache is not None:
            # A failed write keeps the row its request paid for, as a cell's
            # does in fetch_plan().
            try:
                _write_abstract_checkpoint(row, cache, view, include, ident)
            except OSError:
                warnings.warn(
                    _unwritable_warning(repr(ident), cache, "its record is"),
                    stacklevel=2,
                )
        rows.append(row)

    if quota_spent_at is not None:
        warnings.warn(
            _quota_warning(quota_spent_at, not_retrieved, quota),
            ScopusFlowQuotaWarning,
            stacklevel=2,
        )

    out = pd.DataFrame(rows, columns=columns)
    out.attrs["n_requests"] = n_requests
    out.attrs["quota"] = quota
    return out
