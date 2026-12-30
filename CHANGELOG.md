# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- `scopus_search_report()` gives the records retrieved and the records in the
  set apart. A complete harvest that had since been filtered was called
  incomplete, in the methods paragraph too, and the rows left were given as the
  records identified from Scopus. After a de-duplicated merge, item 15 and the
  paragraph gave the rows kept as the records retrieved. Re-run a record made
  from a filtered or de-duplicated set.
- `scopus_combine()` counts the duplicates that earlier merges removed when it
  is given a set that is itself merged. The search record of a cumulative set
  built in steps gave too few records identified and too few duplicates
  removed, and after a last merge without `dedupe` it said that none had been.
  `rule` then lists every rule applied, and `shared_dois` and `filtered` are
  new in `attrs["combined"]`.
- `scopus_search_report()` names the further arguments `fetch_plan()` was
  given, such as `subj="COMP"`, and the page size set through `count`, where it
  said that only the plan's limits applied.
- `scopus_search_report()` no longer says that the year limit of a merged
  harvest is unrecorded beside the expression that states it.
- `read_records()` refuses a file with none of the record columns, such as one
  separated by semicolons, and names the columns it found, where it returned
  the table as it was. `write_records()`, `to_bibtex()` and `to_ris()` refuse
  such a frame too.
- `read_records()` says how to save a CSV that is not encoded as UTF-8, in a
  plain `ValueError`, where the `UnicodeDecodeError` it raised named a byte
  alone.
- `read_records()` keeps every digit of a long whole number, such as an
  identifier, in a column you added to a CSV. Where a value was missing, the
  column was read as floats, so two identifiers could become equal. Such a
  column with a number of 9007199254740992 (2**53) or more is now text.
- `read_records()` keeps the titles 'None', 'null', 'nan' and 'N/A' in a CSV,
  where it read them as missing. Only an empty field and `NA` are missing.
- `extract_dois()` and `diff_dois()` refuse a frame without a `doi` column,
  where they returned its column names as DOIs. They read a string as one DOI,
  where they split it into characters.
- `top()` names the column that a frame lacks, `publication` or `authors`, and
  the columns it has, where it stopped with a bare `KeyError`. A CSV without
  the column reads into such a frame. `year_counts()` does the same for a
  frame without `year`.
- `scopus_search_report()` counts no DOI in a frame without a `doi` column,
  as the R package does, where it stopped with a `KeyError`.
- `extract_dois()`, both diffs, `scopus_combine()` and the corpus writer clean
  a DOI such as `doi: https://doi.org/10.1/a`, where it counted as another
  record.
- `to_bibtex()` writes a DOI as it stands, where it escaped underscores and
  biblatex printed a wrong DOI. Export the records again if a `.bib` file made
  by an earlier release has such a DOI.
- `to_bibtex()` gives a valid entry for a title or abstract with an unpaired
  brace, where BibTeX lost the fields after it and biber stopped. It braces a
  group's name that holds the word 'and', where BibTeX read two authors, and
  gives every entry its own citation key, where records without a year could
  share one and BibTeX dropped the second.
- `scopus_combine()` de-duplicates records that have a DOI column or an
  identifier column alone, where it stopped with a `KeyError`.
- The app says that a harvest may be incomplete only when a cell holds fewer
  records than the API reports for it, where any warning of the package's own
  led to it. A note above the records says so while they are on screen.
- With NiceGUI 3 or later, a tab that loses its connection for a moment keeps
  its harvest and its checkpoints, where the harvest stopped and the
  checkpoints were deleted.
- The app sends the InstToken that your pybliometrics configuration pairs with
  the pasted key, where it searched without it.
- In the app, the note that a demo comparison's counts are illustrative follows
  the mode the comparison ran in, where switching Demo mode on the way removed
  it or put it under real counts. Check plan drops its answer when the plan has
  changed in the meantime, where it showed the count of the earlier plan.
- The script the app writes saves the comparison to `scopus-comparison.csv` and
  plots it only when there is a share to draw, where it saved nothing and ended
  in an error for a search that matched nothing.
- `fetch_plan()` repeats the warning about a cell with fewer records than the
  API reported when it serves that cell from its checkpoint, and names the file
  to delete to fetch it again, where it served the cell without a word.
  `scopus_abstract()` does the same for a short reference list.
- `fetch_plan()` records the arguments that filter the search, such as `subj`,
  in each manifest, and refetches a checkpoint fetched with others, where it
  served it without a warning. A 0.4.0 checkpoint fetched with a filter cannot
  be recognised, so fetch such a harvest again.
- `fetch_plan()` keeps the records of a reply that holds an empty page, a
  missing citation count or a single bare entry, where an error of
  pybliometrics' ended the harvest. A reply that cannot be read names its cell.
- `fetch_plan()` keeps `year` and `citations` numeric when a year has no
  records, and `to_records()` gives `Int64` when a value is missing, where both
  gave `object` columns that `nlargest()` refuses.
- `to_records()` reads a cover date sent as a bare object, where it gave no
  date.
- `fetch_plan()` keeps a title or an issue that reads 'null', 'None', 'n/a' or
  'NA' in a CSV checkpoint, where it read it as missing on resume.
- `scopus_count()` and `scopus_intersections()` take years as a NumPy array or
  a pandas Series, and `scopus_abstract()` takes one `include` name as a
  string, where they raised an error.
- The plotting functions give a new figure a constrained layout, so that a
  plain `savefig()` keeps labels, notes and long row names whole, where it cut
  them off. Calling `plt.tight_layout()` on such a figure now gives a
  matplotlib warning.
- `plot_comparison()` wraps long names and a long reference and fits its legend
  to the axes, where long names ran off the page. It labels each share tick
  with its own value, where ticks at 2.5 and 12.5 read 2% and 12%.
- `plot_comparison()` and `plot_trend()` mark whole years, and give a single
  year an axis one year wide, where they marked half-years or an axis from 1900
  to 2150. They write 2019 and 2020 in full, where the axis read -1 and 0 beside
  '+2.02e3'. `plot_trend()` and `plot_top()` mark whole counts.
- `plot_comparison()` tells a missing count from a year without reference
  records in its caption, and `plot_trend()` names a year without a count below
  the axis, where the gap had no explanation.
- `scopus_combine()` keeps the further arguments of the merged harvests, such
  as `subj="COMP"`, and the search record names them, or says that they differ,
  where it said that no subject limit was applied.
- The search record of a merged harvest says under PRISMA-S items 8 and 9 that
  the year limits are in the search expression, where it called every limit
  unrecorded.
- `compare_topics()` takes its years from a generator, where it returned an
  empty comparison without a word.
- `compare_topics()` counts a repeated term once, where each repeat cost its
  requests again and multiplied the count that `plot_comparison()` gives the
  topic.
- `plot_scopus_intersections()` places its legend in the lower right corner,
  where it covered the line of the top row, and breaks its title beside long
  row names, which matplotlib 3.5 cut off.
- `year_counts()` records whether records have been taken out of the set, and
  `plot_trend()` then says so below the axis, since a year that was filtered
  out is drawn as zero.

### Changed

- In demo mode, the script the app writes says that it runs the search set up
  in the app against Scopus and that its records will differ from the replayed
  ones, where it called itself the live equivalent of records that came from
  another search.

### Documentation

- The app's opening text says that the API key goes only to Elsevier's API,
  where it said that the key stays local.
- The example of `scopus_search_report()` and the plans and quota guide record
  the installed version of scopusflow, where they recorded 0.3.0.
- The docstrings of `scopus_count()` and `fetch_plan()` say that a reply
  without a total counts as 0 matches, as pybliometrics reads it, where the R
  twin gives `NA`.

## [0.4.0] - 2026-11-22

### Upgrading from 0.3.0

#### Changed results

- `fetch_plan()`, `scopus_count()`, `scopus_trend()`, `compare_topics()` and
  `scopus_intersections()` bracket a query with a top-level OR, AND NOT or proximity
  operator before adding the year limit, which a top-level AND NOT took into its
  negation. Re-run such queries, whose `fetch_plan()` checkpoints are fetched again
  once.
- `compare_topics()` sends each comparison as `(reference) AND (term)`, where, without
  `field`, it joined them without brackets, so a reference with a top-level AND NOT
  took the term into its negation and shares could pass 100%. Re-run such comparisons
  made without `field`. Given `field`, only the `query` column differs.
- `fetch_plan()`, `scopus_count()`, `scopus_trend()`, `compare_topics()` and
  `scopus_intersections()` send `refresh=True` unless you pass `refresh`, where
  pybliometrics' cache could answer a re-run with an earlier result. `refresh=False`, or
  a number of days, uses that cache again and warns when it answers.
- `fetch_plan()` records each checkpoint's query, view, page size and paging in a
  manifest beside it and serves it only to a matching cell, where an empty checkpoint
  served any plan and a `COMPLETE` one a `STANDARD` plan. Empty 0.3.0 checkpoints are
  fetched again.
- `scopus_query()` brackets each term of several words, other than a quoted or braced
  phrase or a bracketed or field-tagged group, when it joins terms without `field`, so
  `scopus_query("machine learning", "deep learning", op="OR")` gives
  `(machine learning) OR (deep learning)`, where the unbracketed join reads as
  `machine AND (learning OR deep) AND learning` under the operator order of Elsevier's
  search tips.
- `scopus_abstract()` checkpoints only successful retrievals, so a failed identifier is
  retried on resume, where its NA row was read back as data. NA rows that 0.3.0
  checkpointed are still read back, so delete their checkpoint files to retry them.
- Checkpoints are written atomically. An unreadable one, which stopped every resume, or
  one lacking a record column, which was served, is fetched again with a warning. A
  0.3.0 CSV checkpoint cut short by an interrupted run can still be served, so re-run
  that plan with `resume=False`.
- A CSV checkpoint resumes with `scopus_id` as text and `year` and `citations` as whole
  numbers, where they were read back as numbers, as floats once a value was missing, so
  a resumed record could carry a different identifier.
- A missing EID or citation count in search or abstract results gives NA, where an
  absent EID became the string `"nan"` in `scopus_id` and a missing citation count
  raised an error or, in `scopus_abstract()`, lost the row.
- `scopus_abstract()` trims identifiers, drops the `SCOPUS_ID:` prefix under
  `by="scopus_id"` and sends integer Scopus IDs as text, where it sent them as given.
  `corpus()` drops blank identifiers with a warning, as it drops missing ones.
- `scopus_abstract()` keeps a document's row when pybliometrics cannot parse a keyword
  entry without text (pybliometrics issue 436), leaving its keywords NA with a warning,
  where it lost the whole row. pybliometrics 4.5 drops such an author keyword itself.
- Once the quota is spent, `scopus_abstract()` and `corpus()` give an NA row to an
  identifier that pybliometrics' own cache holds, where 0.3.0 returned its cached
  record.
- `corpus(view="REF")` no longer asks `scopus_abstract()` for author keywords, which
  REF does not carry, so a run resumed from the checkpoints 0.3.0 wrote for that view
  fetches those abstracts again, spending Abstract Retrieval quota.
- `year_counts()` gives zero for each searched year without records or, for a set
  without a plan or year limit, each year between its first and last, where it left them
  out and `plot_trend()` drew a line across them. `fill=False` gives the 0.3.0 output.
- `top()` strips sources and authors of spaces, tabs and line breaks alone and drops
  blank sources, where it stripped authors of any white space and sources of none.
- `top()` orders tied values in byte order, keeping those that sort first at the
  cut-off, where it kept an arbitrary subset of them.
- `fetch_plan()` and `to_records()` join a `COMPLETE` harvest's authors with `"; "`,
  where they kept pybliometrics' `";"`, which the R twin read as one author, and drop
  the trailing comma of a name without a given name.
- `scopus_abstract()` counts each document it requests once in `n_requests`, where a
  step failing after the response arrived counted it twice, and leaves out the rows
  pybliometrics answered from its own cache.
- `scopus_trend()` sends a whole-number float year, such as 2015.0, as
  `PUBYEAR IS 2015`, where it sent `PUBYEAR IS 2015.0`.
- `example_records()` gives the U+2010 hyphen in five author names as the ASCII hyphen,
  where it kept U+2010, so those names now match the R twin's corpus.
- The app trims the query before every request, so it sends the query the script panel
  shows, where 'Fetch records' sent it as typed.

#### Changed interface

- `SearchPlan`, `scopus_count()`, `scopus_trend()`, `compare_topics()` and
  `scopus_intersections()` refuse with `ValueError`, before any request, unbalanced
  brackets, quotation marks or braces and the `LIMIT-TO()` and `EXCLUDE()` refinements
  that the Search API ignores, with which a search ran unfiltered.
- `wrap_field()` and `SearchPlan` given `field` refuse with `ValueError` a query, and
  `scopus_query()` given `field` a term, that already opens with a field tag, where they
  nested the tags, which the API rejects. `scopus_count()` and `compare_topics()`
  refuse such a query before the request.
- `years`, wherever a function takes it, must hold whole numbers from 1700 to 2200, so a
  fraction, a year outside that range or a numeric string such as `"2015"` raises
  `ValueError`, where only `compare_topics()` refused the first two and every function
  took the third.
- scopusflow requires pybliometrics 4.4 or later, and its `app` extra NiceGUI 2.14 or
  later.
- `corpus()` returns a `scopus_id` column in second place, so code that selects its
  columns by position needs updating.
- `scopus_trend()` takes `field` third, before `view`, so a view passed by position, as
  in `scopus_trend(q, years, "COMPLETE")`, is taken as a field tag. Pass `view=` by
  name.
- `fetch_plan(subscriber=False)` pages by offset, as pybliometrics documents, where
  scopusflow overrode it with cursor paging, so a cell over 5000 records raises
  `ScopusQueryError` and 0.3.0 checkpoints are fetched again. Drop `subscriber=False` to
  page by cursor as 0.3.0 did.
- `SearchPlan` stores `years` sorted and without repeats, as a tuple, and `field`
  stripped and upper-cased. It raises `ValueError`, when the plan is built, for a
  `field` that is not a string of letters and hyphens.
- `scopus_abstract()` raises `TypeError` for `ids` that are not one identifier, a list,
  a tuple, a pandas Series or Index or a NumPy array, such as a set, which it accepted.
- `scopus_abstract()` raises, before any request, `ValueError` for a missing or blank
  identifier and `TypeError` for one that is neither text nor an integer, such as a
  float, even a whole one. `corpus()` raises the same `TypeError` for such a value in
  its `by` column.
- `scopus_abstract(include=("keywords",))` raises `ValueError` unless `view="FULL"`,
  where other views gave an empty column.
- `fetch_plan()`, `scopus_count()`, `scopus_trend()`, `compare_topics()` and
  `scopus_intersections()` raise `ScopusFlowConfigError`, a `RuntimeError`, before any
  request, when `pybliometrics.init()` has not been called in the session, where
  pybliometrics raised `FileNotFoundError` ('No configuration file found').
- `scopus_abstract()` and `corpus()` raise `ScopusFlowConfigError`, before any request,
  when `pybliometrics.init()` has not been called in the session, where they gave every
  identifier an NA row with a warning.
- `plot_trend()` raises `ValueError` for an empty trend, where it drew empty axes or
  failed inside numpy, depending on the versions installed.
- `top()` raises `ValueError` for an `n` that is not a positive whole number, where
  `n=-1` returned all but the last value.
- `fetch_plan()`, `scopus_abstract()` and `corpus()` refuse with `ValueError`, before
  any request, a `cache_dir` in which no file can be created, where 0.3.0 read its
  checkpoints and lost any records it fetched to an error. Copy a read-only cache to a
  writable directory.
- `scopusflow-gui` rejects an unknown flag, where it ignored one, and gains `--version`,
  `--host`, `--port` and `--no-browser`. Reinstall an editable install, since its entry
  point has moved.

#### Changed output

- `to_bibtex()` and `to_ris()` write a name ending in initials as 'Surname, I.', where
  BibTeX read the initials as the family name and Zotero kept each RIS author as one
  field. Citation keys are unchanged.
- `to_bibtex()` spaces run-together initials, which BibTeX read as one given name, and
  protects words such as DNA in titles from lower-casing.
- `to_ris()` gives the source title as `T2` in place of `JO` and adds `DB  - Scopus` and
  the EID as `AN`.
- `to_ris()` and `to_bibtex()` export an `authkeywords` or `abstract` column, as a
  `COMPLETE` harvest (the abstract with `fields="extended"`) or `scopus_abstract()`
  gives, where they wrote neither.
- `top(by="author")` warns once per process that a set recorded as retrieved under
  `STANDARD` names first authors only. Sets retrieved by 0.3.0 record no view and do not
  warn.
- When the years plotted reach the year of retrieval, `plot_trend()` adds a note below
  the axis saying that it and any later year were incomplete when retrieved. It reads
  the year from `attrs["retrieved_at"]`, which `scopus_trend()` records and
  `year_counts()` keeps.
- `scopus_abstract()` and `corpus()` stop requesting at a spent quota and give the
  remaining identifiers their NA rows with one `ScopusFlowQuotaWarning`, where they
  requested each and warned for each.
- `fetch_plan()` warns when a cell returns fewer records than the API reported for it.
- `SearchPlan`, `scopus_count()`, `scopus_trend()`, `compare_topics()` and
  `scopus_intersections()` warn with `scopusflow.query.QuerySyntaxWarning` for
  `INDEXTERMS()`, which pybliometrics documents as not working through the Search API.
- `plot_top()` raises a `ValueError` saying that the tally is empty, where its
  `ValueError` concerned an empty sequence.
- The app's generated script downloads as `scopusflow-script.py`, where a script saved
  as `scopusflow.py` imported itself in place of the package when run from its folder.
- The script the app generates keeps each plan's checkpoints in a directory of its own,
  where plans shared `harvest` and overwrote each other's checkpoints. A script
  generated now does not resume from the checkpoints of one generated by 0.3.0.
- The script the app generates records the scopusflow version, notes when demo mode was
  on, calls `pybliometrics.init()`, writes the search record to
  `scopus-search-record.md` and includes a comparison run with 'Partition by year' off,
  which it left out.

### Added

- `scopus_search_report()` writes up a harvest, or a plan not yet run, as a PRISMA-S
  search record (Rethlefsen et al., 2021) with the PRISMA 2020 identification counts,
  returned as a `SearchReport`. Its `format(style="paragraph")` gives a methods
  paragraph, and `scopus_search_report(file=)` writes the record as Markdown.
  `PRISMA_S_ITEMS` names the 16 items.
- The app's 'Search record (.md)' button downloads that record. In demo mode, the record
  says that it describes no search that was run.
- `scopus_combine()` binds record sets and renumbers `entry_number`. `dedupe=True`, also
  spelled `"id_or_shared_doi"`, keeps one copy of each record, matched by Scopus
  identifier or, for a record without one, by DOI, and counts the duplicates removed.
  `dedupe="id_or_doi"` and `"id_then_doi"` apply other rules.
- `fetch_plan()` gains `cursor`. `cursor=False` pages by offset, for keys without a
  Scopus subscription, and raises `ScopusQueryError` naming any cell that matches more
  than 5000 records. The default keeps cursor paging, and a checkpoint serves only a
  request in its own paging mode.
- `fetch_plan()` and `to_records()` gain `fields="extended"`, adding the document type,
  source type, volume, issue, pages, ISSN, PubMed identifier, open-access status and,
  under `COMPLETE`, the abstract, at no extra quota. `EXTENDED_COLUMNS` names the
  columns both views add.
- With `fields="extended"`, `to_ris()` and `to_bibtex()` type conference papers,
  conference reviews, chapters and books by their Scopus document type and add the
  volume, issue, pages, ISSN and, in RIS, the document type as `M3`.
- `scopus_abstract(include=("index_terms",))` returns the index keywords Scopus assigns,
  in an `idxterms` column, under `view="FULL"`. `corpus()` gains `keywords`, to use them
  alone (`"index"`) or with the author keywords (`"both"`). The default, `"author"`, is
  unchanged.
- `write_corpus()` writes, and `to_theoryforge_corpus()` returns, a `corpus()` result in
  theoryforge's corpus schema, with a `provenance` block, keying cited works on the
  Scopus identifier so that a work is one node however its DOI is written.
- `diff_records()` compares two harvests record by record, matching records as
  `scopus_combine(dedupe=True)` does. It gives each record's citation counts in both and
  marks as `conflict` a record whose DOI the other harvest gives to a different record.
- `write_records()` and `read_records()` save a record set and read it back, the file
  extension choosing parquet, which keeps the provenance and needs the new `parquet`
  extra, or CSV, read back with the record schema.
- `SearchPlan` gains `page_size`, by default the largest page the view allows (200 for
  `STANDARD`, 25 for `COMPLETE`), which `fetch_plan()` sends, and `to_dict()` and
  `from_dict()`, which turn a plan into a plain dict and back.
- `scopus_trend()` gains `field`, which wraps the query in a field tag, as in
  `scopus_count()`.
- `TREND_COLUMNS`, `COMPARISON_COLUMNS` and `ABSTRACT_COLUMNS` are exported from the
  package top level.
- The app's 'Search in' selector offers '(none)', which sends the query without a field
  tag.

### Changed

- `fetch_plan()` records its provenance in the harvest's `attrs`: the plan, the first
  and last retrieval times, the scopusflow version, the paging mode, the view and each
  cell's record count beside the total the API reported.
- A harvest stopped through `should_stop` records `attrs["stopped_early"]`,
  `attrs["cells_planned"]` and `attrs["cells_run"]`, and the app says that it stopped
  after k of N cells, where it announced the records retrieved.
- The app shows a harvest's warnings in its live terminal and says that a harvest that
  warned may be incomplete, where it announced it as a success.
- In demo mode, the app says above the records that they were replayed from the bundled
  example harvest and were not retrieved from Scopus. Before a harvest, the results
  area says that the records will appear there.
- `corpus()` reports its requests and the quota left in `attrs["n_requests"]` and
  `attrs["quota"]`, and records the search expression, when the search that found the
  records ran and the kind of keyword as `attrs["query"]`, `attrs["retrieved_at"]` and
  `attrs["keywords"]`.
- `diff_dois()` counts the records it could not compare for want of a DOI in
  `attrs["n_old_without_doi"]` and `attrs["n_new_without_doi"]`.
- The app draws its buttons, focus rings and progress bars in a deep teal on which the
  buttons' white text has the contrast it needs, each figure has a name a screen reader
  reads and the page has a top-level heading.
- The package metadata lists Python 3.15, on which the tests pass.
- The `docs` extra requires markdown-exec 1.12.3 or later, where it allowed 1.8.

### Fixed

- A checkpoint that `fetch_plan()`, `scopus_abstract()` or `corpus()` fails to write, as
  on a full disk, gives a warning, and its records are kept, where they were lost to an
  error.
- `scopus_intersections()` uses as given a concept that opens with a tag of
  `FIELD_TAGS` written with a space before the bracket, as the web interface writes
  `TITLE-ABS-KEY ( x )`, where it wrapped it in `field` again and the API refused it.
- Each app session keeps its checkpoints in a directory of its own, so closing one tab
  no longer deletes another's mid-harvest.
- The app runs one harvest, plan check or comparison at a time, where a harvest could
  start during a comparison and a comparison could start twice.
- `fetch_plan()` runs a plan with `partition="none"` and whole-number float years, such
  as 2015.0, where it raised `ValueError`.
- The app's size note clears when the search whose size it gave changes, where it
  stayed on screen for a different search.
- The app shows a short note in place of a figure it cannot draw, where the error took
  the export buttons away, and shows its year range and progress bar only while they
  apply.

### Security

- The app keeps a pasted API key in memory, where it wrote it to
  `~/.config/pybliometrics.cfg` on a machine without a pybliometrics configuration.
  On such a machine, it caches responses in a temporary directory removed when the app
  stops.

### Documentation

- The guide to designing queries describes the offline query checks and gives a recipe
  for testing a strategy's relative recall against records known to be relevant,
  following Sampson et al. (2006) and Bramer et al. (2018). It also explains loose and
  exact phrases and why a query mixing operators needs brackets.
- The guides no longer present the bundled corpus as the result of an unquoted search.
  It came from an exact-phrase search in OpenAlex, and the demonstration plan and live
  searches quote the phrase, since Scopus joins the words of an unquoted phrase with
  AND.
- The API reference gives a topic comparison's cost as (terms + 1) × years requests,
  where it gave one count request per term per year.
- The app guide no longer promises that a run stopped by the quota resumes in a later
  session, and points to the generated script for a harvest that has to continue after
  the session ends. It says that demo mode is on whenever the app opens in a tab, where
  it said only the first time, and it and the `launch()` docstring no longer say that
  the app binds to `127.0.0.1` whatever host it is given.
- The guide to building a reference set says that a harvest under the default
  `STANDARD` view names the first author of each record alone, so each RIS or BibTeX
  entry has one author, and that `view="COMPLETE"` gives the author list, where it said
  that a live harvest returned every author.
- The guides show `pybliometrics.init()`, which pybliometrics 4 requires in every
  session, before the first live call, where they implied that a configuration file was
  enough.
- The guides and the `scopus_abstract()` and `corpus()` docstrings no longer say that
  REF reference lists are truncated, since `scopus_abstract(view="REF")` and
  `corpus(view="REF")` return the whole list at one request per 40 references.
- The tracking guide keeps its baseline with `write_records()` and `read_records()`,
  where its CSV route read `scopus_id` back as a number, and gives the correct counts of
  new and shared papers, saying that records without a DOI were not compared.
- The guides say that a refused entitlement stops a batch of abstracts, and the planning
  guide that `scopus_count()` also counts the years between those of a year-partitioned
  plan with gaps. The `to_records()` docstring gives a missing author keyword as a value
  that `pandas.isna` recognises, where it said `None`.
- The guides no longer say that the 5000-record offset ceiling forces a partition by
  year, since `fetch_plan()` pages by cursor unless given `cursor=False`, and give the
  partition's reasons as per-year checkpoints, completeness checks and progress.
- Install commands in the documentation give extras in double quotes and carry no
  trailing comments, so they paste into any shell.
- The `plot_comparison()` docstring says that the legend sits inside the axes with or
  without `legend_inside=True`, where it said that `legend_inside=True` saved the width
  of a legend outside the axes.
- The docstrings are reworded for plainer English. The `scopus_query()` and
  `to_records()` docstrings no longer state one operator order as fact. They say that
  the brackets `scopus_query()` adds give a query the same reading under either order
  the guide to designing queries describes.
- The guide to designing queries links an archived copy of Feldner (2025), since the
  blog.scopus.com page is no longer served and its elsevier.com successor no longer
  carries the announced operator order.
- Citations were checked against their published records. Besides linking an archived
  copy of Feldner (2025), the guide to designing queries adds that Elsevier's search
  tips say the change of operator order is due in 2026. The `diff_dois()` docstring
  says, citing Gorraiz et al. (2016), that a share of what Scopus indexes carries no
  DOI, where it said that Scopus gives none. The `scopus_abstract()` docstring names the
  index keywords as a field that Elsevier's documentation lists as available only on
  request, where it named the author keywords and said to request them from an account
  contact. The `scopus_search_report()` docstring lists the PRISMA-S Group among the
  authors of Rethlefsen et al. (2021).
- The README and the guide to the app say that the app sends the API key only to
  Elsevier's API, as the `scopusflow.app` docstring does, where they said that the key
  never leaves the machine.

## [0.3.0] - 2026-07-23

### Added

- `example_records()` returns a bundled worked-example harvest of 138 real
  journal articles on graphene supercapacitors, 2015 to 2024, over the standard
  `RECORD_COLUMNS` schema. The records come from OpenAlex, whose metadata is
  released under CC0; Scopus terms do not permit redistributing retrieved
  records. They are the same corpus the R twin ships.

### Changed

- Every guide and reference example now runs on that bundled harvest, where a
  fabricated frame used to stand in, with the live API call shown alongside. The
  app's demo mode replays it too, so a first visit shows real articles and a real
  publication curve. A demo cell for a year outside the corpus returns nothing and
  says so in the log, since padding it out with a neighbouring year's rows would
  double records up. The app's year slider opens on the corpus span, and the demo
  comparison, whose counts are still simulated, now says so beneath the figure.

### Fixed

- `extract_dois` no longer emits the literal `<NA>` for a record with no DOI,
  which a nullable string column produces where a float NaN would have been
  skipped.

## [0.2.0] - 2026-07-15

### Added

- Concept intersections: `scopus_intersections` sizes a named set of concepts
  and their overlaps from the count endpoint (one cheap request per row, no
  harvest), accepting bare terms wrapped in a field tag or complete field-tagged
  expressions used as given, with optional short labels for the intersection
  rows. `plot_scopus_intersections` draws the result as a log-scale lollipop
  chart with a focal set accented. This brings the Python package to parity with
  the R `scopus_intersections()` and `plot_scopus_intersections()`.

## [0.1.0] - 2026-07-10

First release: a reproducible workflow layer over
[pybliometrics](https://pybliometrics.readthedocs.io) for Scopus searches, and
the Python twin of the R package
[scopusflow](https://pablobernabeu.github.io/scopusflow/).

### Added

- Search planning and queries: `SearchPlan` describes a search before running
  it and can be partitioned by year, a field-tagged boolean query builder
  (`scopus_query`, `wrap_field`) with a reference table of Scopus field tags,
  and cheap result-size lookups (`scopus_count`) for quota-aware pre-flight
  sizing.
- Harvesting: resumable, checkpointed retrieval of a plan (`fetch_plan`), with
  per-cell progress logging on the `scopusflow` logger and co-operative
  cancellation (`should_stop`). Checkpoints are keyed by the whole plan, and on
  resume the recorded query is compared against the cell's, so a cache
  directory written by a different plan is refetched with a warning rather
  than silently reused.
- Records: one stable, tidy record schema across query types (`to_records`,
  `RECORD_COLUMNS`), with an `authkeywords` column added when
  `SearchPlan(view="COMPLETE")` is used, at no request cost beyond that view's
  own smaller page size.
- Abstract retrieval: batch, per-identifier-resilient `scopus_abstract`
  (default `view="META_ABS"`, so a plain call returns the abstract text), with
  `include=("references", "keywords")` for a document's own reference list and
  author keywords, per-identifier caching keyed by view and `include`
  selection (`cache_dir`/`resume`), `n_requests`/`quota` accounting, a warning
  when the references returned fall short of the document's reported
  `refcount`, and a clear `ScopusFlowForbiddenError` on an entitlement 403
  that stops the batch, suggesting the other of `"FULL"`/`"REF"` only when the
  refused view was one of those two.
- Corpus assembly: `corpus` combines a search result with abstract retrieval
  into a minimal `id`/`title`/`year`/`keywords`/`references` shape for
  downstream tools such as keyword co-occurrence or citation-network analysis,
  covered by the *Author keywords and references* guide.
- Trends and comparison: annual publication trends (`scopus_trend`,
  `year_counts`) computed from cheap result-size lookups, and topic-trend
  comparison (`compare_topics`) with per-step progress logging. The
  comparison's documented count-request cost includes the reference topic:
  (terms + 1) x years.
- Summaries and change tracking: source and author top tallies (`top`), DOI
  extraction and change tracking between runs (`extract_dois`, `diff_dois`).
- Plots: brand-themed matplotlib figures for trends (`plot_trend`), top
  tallies (`plot_top`, labelling each bar with its count and reserving x-axis
  headroom so the longest label stays inside the axes) and topic comparison
  (`plot_comparison`, mirroring the R `plot_scopus_comparison`): illustrative
  Wilson stability bands with a Source/Wilson caption, a percent-formatted
  y-axis, record counts in the labels by default (`counts_in_legend`), the
  reference topic named in a subtitle, colour-matched end-of-line labels
  spread apart at draw time in the same order as the line ends, an optional
  `legend_inside` placing the legend in the emptiest corner, and full schema
  validation with a friendly `ValueError`.
- Reference-manager export to BibTeX and RIS (`to_bibtex`, `to_ris`), so a
  search carries into Zotero, EndNote, Mendeley or a LaTeX bibliography.
- A local, code-free NiceGUI app (`scopusflow-gui`, the `app` extra) that
  drives the whole workflow through a browser tab: a background harvest with a
  live progress terminal, every choice (including the chosen `view` and the
  comparison) mirrored back as a runnable Python script, results shown as a
  paginated table and plots with export, a Compare topics card with highlight,
  stability-band and counts-in-label controls plus a count-request cost
  estimate and CSV export, and a demo mode that needs no key. Harvest
  checkpoints live under the temp directory and are removed when the tab
  closes, so search terms do not linger on disk. Duplicate comparison terms
  are dropped, a zero-record harvest is reported as a warning, and the
  controls carry visible labels.
- Documentation guides that execute their examples, so tables and plots appear
  inline as on a knitted vignette.

[Unreleased]: https://github.com/pablobernabeu/scopusflow-py/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/pablobernabeu/scopusflow-py/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/pablobernabeu/scopusflow-py/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/pablobernabeu/scopusflow-py/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/pablobernabeu/scopusflow-py/releases/tag/v0.1.0
