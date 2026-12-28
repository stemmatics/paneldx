"""Resolve every DOI and arXiv ID cited in the repository and compare titles.

    python -m scripts.check_references                  # the default file set
    python -m scripts.check_references docs/ refs.bib   # files or directories
    python -m scripts.check_references --offline        # list citations only

A DOI is looked up in Crossref (https://api.crossref.org/works/<doi>); one that
Crossref does not hold (DataCite DOIs: Zenodo, Dataverse, PhysioNet, UCI) is
looked up through doi.org content negotiation, and one with no metadata there
either is checked for existence in the DOI handle system. An arXiv ID is looked
up in the arXiv API (https://export.arxiv.org/api/query?id_list=).

Where a title is written next to the citation it is compared with the
registered title after normalisation (case, accents, punctuation, LaTeX
braces). In a BibTeX entry the title is the entry's ``title`` field; anywhere
else it is searched for in the text just before the identifier, so a citation
written as "Authors. Title. Journal. doi:..." is compared and one written as
"Ladenson 1975, doi:..." is reported with its registered title for a person to
read.

Each citation gets one status:

- ``OK``: it resolves, and the title written next to it, if any, matches;
- ``MISMATCH``: it resolves, but the title written next to it differs, or a
  BibTeX entry's year is not one the registry gives;
- ``NOT FOUND``: the registry says the identifier does not exist;
- ``UNREACHABLE``: the registry could not be asked (network error, timeout or
  repeated server error). Not a verdict on the citation.

Requests are sequential, with a short pause between them and retries on
server errors and timeouts. The exit status is 1 when any citation is
MISMATCH or NOT FOUND, else 0.
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_PATHS = (
    "README.md",
    "ROADMAP.md",
    "CITATION.cff",
    ".zenodo.json",
    "docs",
    "paneldx",
    "case_studies",
    "scripts",
    "validation/README.md",
    "validation/protocol/protocol.md",
    "validation/protocol/protocol.json",
    "validation/manifests/datasets.json",
)
SUFFIXES = {".md", ".py", ".cff", ".json", ".bib", ".txt", ".rst", ".yaml", ".yml", ".toml"}
# Files that hold identifiers as test or example data, not as citations.
SKIP_FILES = {"scripts/check_references.py"}

USER_AGENT = "paneldx-reference-check"
TIMEOUT = 20.0
PAUSE = 0.5  # seconds between requests to one service
ARXIV_PAUSE = 3.0  # arXiv asks for at most one request every three seconds
RETRIES = 3

OK, MISMATCH, NOT_FOUND, UNREACHABLE = "OK", "MISMATCH", "NOT FOUND", "UNREACHABLE"
TITLE_MATCH = 0.9  # word-level similarity at or above which a written title matches
TITLE_GIVEN = 0.6  # below this, no title is taken to be written near the citation
CONTEXT_CHARS = 600

DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>`\\\]{}|]+")
ARXIV = re.compile(
    r"(?i)(?:\barxiv\s*:\s*|arxiv\.org/(?:abs|pdf)/)"
    r"(?P<id>\d{4}\.\d{4,5}|[a-z][a-z\-]+(?:\.[a-z]{2})?/\d{7})(?:v\d+)?"
)
BIB_ENTRY = re.compile(r"@(?P<type>\w+)\s*\{\s*(?P<key>[^,\s]+)\s*,", re.MULTILINE)
BIB_FIELD = re.compile(r"(?P<name>\w+)\s*=\s*", re.MULTILINE)
YEAR = re.compile(r"\b(1[89]\d\d|20\d\d)\b")
TRAILING = ".,;:"
FILE_SUFFIXES = (".svg", ".png", ".pdf", ".html")


@dataclass
class Citation:
    """One identifier at one place in one file."""

    kind: str  # "doi" or "arxiv"
    identifier: str
    path: str
    line: int
    context: str = ""  # text just before the identifier, where a title would be
    title: str | None = None  # a title stated explicitly (BibTeX)
    year: str | None = None  # a year stated explicitly (BibTeX)


@dataclass
class Result:
    citation: Citation
    status: str
    registered_title: str | None = None
    registered_years: list[str] = field(default_factory=list)
    similarity: float | None = None
    note: str = ""


# --------------------------------------------------------------------------
# extraction
# --------------------------------------------------------------------------


def clean_doi(raw: str) -> str:
    """A DOI as matched in running text, without the punctuation that follows it."""
    doi = raw
    while True:
        before = doi
        doi = doi.rstrip(TRAILING)
        if doi.endswith(")") and doi.count(")") > doi.count("("):
            doi = doi[:-1]
        for suffix in FILE_SUFFIXES:
            if doi.lower().endswith(suffix):
                doi = doi[: -len(suffix)]
        if doi == before:
            return doi


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _strip_braces(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("{", "").replace("}", "")).strip()


def _braced(body: str, start: int) -> str:
    """The text inside the brace that opens at ``start``, up to its matching close."""
    depth = 0
    for i in range(start, len(body)):
        depth += {"{": 1, "}": -1}.get(body[i], 0)
        if depth == 0:
            return body[start + 1 : i]
    return body[start + 1 :]


def _bib_value(body: str, start: int) -> str:
    """The value of a BibTeX field starting at ``start``: braced, quoted or bare."""
    if start >= len(body):
        return ""
    opener = body[start]
    if opener == "{":
        return _braced(body, start)
    if opener == '"':
        end = body.find('"', start + 1)
        return body[start + 1 : end if end >= 0 else len(body)]
    match = re.match(r"[^,}\s]+", body[start:])
    return match.group(0) if match else ""


def bib_citations(text: str, path: str) -> list[Citation]:
    """DOIs and arXiv eprints of each BibTeX entry, with the entry's own title and year."""
    out: list[Citation] = []
    starts = [m for m in BIB_ENTRY.finditer(text)]
    for n, entry in enumerate(starts):
        end = starts[n + 1].start() if n + 1 < len(starts) else len(text)
        body = text[entry.end() : end]
        fields = {
            m.group("name").lower(): _bib_value(body, m.end()) for m in BIB_FIELD.finditer(body)
        }
        title = _strip_braces(fields["title"]) if "title" in fields else None
        year = fields.get("year", "").strip() or None
        line = _line_of(text, entry.start())
        if fields.get("doi"):
            doi = clean_doi(fields["doi"].strip())
            out.append(Citation("doi", doi, path, line, title=title, year=year))
        eprint = fields.get("eprint", "").strip()
        prefix = fields.get("archiveprefix", "").strip().lower()
        if eprint and (prefix == "arxiv" or re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", eprint)):
            arxiv_id = re.sub(r"v\d+$", "", eprint)
            out.append(Citation("arxiv", arxiv_id, path, line, title=title, year=year))
    return out


def text_citations(text: str, path: str) -> list[Citation]:
    """DOIs and arXiv IDs in running text, each with the text just before it."""
    found: list[tuple[int, int, str, str]] = []
    for m in DOI.finditer(text):
        found.append((m.start(), m.end(), "doi", clean_doi(m.group(0))))
    for m in ARXIV.finditer(text):
        found.append((m.start(), m.end(), "arxiv", m.group("id")))
    found.sort()
    out: list[Citation] = []
    previous_end = 0
    for start, end, kind, identifier in found:
        context = text[max(previous_end, start - CONTEXT_CHARS) : start]
        out.append(Citation(kind, identifier, path, _line_of(text, start), context=context))
        previous_end = end
    return out


def extract(text: str, path: str) -> list[Citation]:
    """Every citation in one file, the first occurrence of each identifier per line."""
    raw = bib_citations(text, path) if path.endswith(".bib") else text_citations(text, path)
    seen: set[tuple[str, str, int]] = set()
    out = []
    for c in raw:
        key = (c.kind, c.identifier.lower(), c.line)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def files_under(paths: Iterable[str], root: Path = ROOT) -> list[Path]:
    out: list[Path] = []
    for name in paths:
        path = Path(name)
        path = path if path.is_absolute() else root / path
        if path.is_dir():
            out.extend(
                p
                for p in sorted(path.rglob("*"))
                if p.is_file() and p.suffix in SUFFIXES and "__pycache__" not in p.parts
            )
        elif path.is_file():
            out.append(path)
        else:
            print(f"warning: {name} does not exist", file=sys.stderr)
    return out


def _display(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root))
    except ValueError:
        return str(path)


def collect(paths: Iterable[str], root: Path = ROOT) -> list[Citation]:
    out: list[Citation] = []
    for path in files_under(paths, root):
        shown = _display(path, root)
        if shown in SKIP_FILES:
            continue
        out.extend(extract(path.read_text(encoding="utf-8", errors="replace"), shown))
    return out


# --------------------------------------------------------------------------
# comparison
# --------------------------------------------------------------------------


def normalise(text: str) -> str:
    """Lower case, no accents, LaTeX accent commands or punctuation, single spaces."""
    text = re.sub(r"\\[`'^\"~=.uvHcdbk]\s*", "", text)  # LaTeX accents: \'e, \`a, \"o
    text = re.sub(r"<[^>]+>", " ", text)  # markup in registered titles (<i>, <sub>)
    text = text.replace("{", "").replace("}", "")  # BibTeX case protection: {DRAMS}
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^0-9a-z]+", " ", text.casefold())
    return re.sub(r"\s+", " ", text).strip()


def similarity(title: str, written: str) -> float:
    """Word-level similarity of a registered title and a written one, 0 to 1."""
    return difflib.SequenceMatcher(
        None, normalise(title).split(), normalise(written).split()
    ).ratio()


def best_in_context(title: str, context: str) -> float:
    """The best match of a registered title anywhere in the text before a citation.

    Every run of context words as long as the title (and two words either side
    of that length) is compared with it, so a title embedded in a reference
    string is found wherever it sits.
    """
    want = normalise(title).split()
    have = normalise(context).split()
    if not want or not have:
        return 0.0
    best = 0.0
    for size in range(max(1, len(want) - 2), len(want) + 3):
        for i in range(max(1, len(have) - size + 1)):
            score = difflib.SequenceMatcher(None, want, have[i : i + size]).ratio()
            best = max(best, score)
    return best


def _title_verdict(citation: Citation, titles: Sequence[str]) -> tuple[str, float, str]:
    """Status, similarity and note for the title written next to a citation."""
    if citation.title is not None:
        score = max(similarity(t, citation.title) for t in titles)
    else:
        score = max(best_in_context(t, citation.context) for t in titles)
    if citation.title is None and score < TITLE_GIVEN:
        return OK, score, "no title written next to it; read the registered title"
    if score < TITLE_MATCH:
        return MISMATCH, score, "written title differs from the registered one"
    return OK, score, "title matches"


def _year_problem(citation: Citation, years: Sequence[str], later_ok: bool) -> str | None:
    """Why the written year disagrees with the registry, or None."""
    if not (citation.year and years) or citation.year in years:
        return None
    if later_ok and citation.year > max(years):
        return None
    return f"year {citation.year} written, registry gives {'/'.join(years)}"


def judge(
    citation: Citation, titles: Sequence[str], years: Sequence[str], later_ok: bool = False
) -> Result:
    """Compare a resolved citation's written title and year with the registered ones.

    ``later_ok``: a written year after the registered one is not a mismatch. An
    arXiv preprint is dated when it was posted, and the version a reference
    cites is often the one published a year or two later.
    """
    if not titles:
        return Result(citation, OK, None, list(years), note="resolves; registry gives no title")
    status, score, note = _title_verdict(citation, titles)
    result = Result(citation, status, titles[0], list(years), round(score, 3), note)
    problem = _year_problem(citation, years, later_ok)
    if problem:
        result.status = MISMATCH
        result.note = f"{note}; {problem}"
    return result


# --------------------------------------------------------------------------
# network
# --------------------------------------------------------------------------


class Unreachable(Exception):
    """The service could not be asked; not a statement about the identifier."""


class Missing(Exception):
    """The service answered that the identifier does not exist."""


def fetch(url: str, accept: str = "application/json") -> bytes:
    """GET with retries on timeouts, connection errors, 429 and 5xx; 404 raises Missing."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    delay = 2.0
    last = ""
    for attempt in range(RETRIES):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                body: bytes = response.read()
                return body
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):
                raise Missing(f"HTTP {exc.code}") from exc
            if exc.code != 429 and exc.code < 500:
                raise Unreachable(f"HTTP {exc.code}") from exc
            last = f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = str(getattr(exc, "reason", exc)) or type(exc).__name__
        if attempt + 1 < RETRIES:
            time.sleep(delay)
            delay *= 2
    raise Unreachable(last or "no response")


def _years(message: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for key in ("issued", "published-print", "published-online", "published", "created"):
        if key == "created" and out:
            break
        parts = (message.get(key) or {}).get("date-parts") or [[None]]
        year = parts[0][0] if parts and parts[0] else None
        if year and str(year) not in out:
            out.append(str(year))
    return out


def _titles(message: dict[str, Any]) -> list[str]:
    title = message.get("title")
    titles = [title] if isinstance(title, str) else [t for t in title or [] if t]
    titles = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip() for t in titles]
    subtitles = message.get("subtitle") or []
    if titles and subtitles:
        titles.append(f"{titles[0]}: {subtitles[0]}")
    return titles


def resolve_doi(doi: str) -> tuple[list[str], list[str], str]:
    """Registered titles, years and where they came from. Raises Missing or Unreachable."""
    quoted = urllib.parse.quote(doi, safe="/()")
    # Not in Crossref: try doi.org's own metadata next.
    with contextlib.suppress(Missing):
        body = fetch(f"https://api.crossref.org/works/{quoted}")
        message = json.loads(body)["message"]
        return _titles(message), _years(message), "Crossref"
    time.sleep(PAUSE)
    # No CSL record (Missing propagates): fall back to the handle system.
    with contextlib.suppress(Unreachable, ValueError):
        body = fetch(f"https://doi.org/{quoted}", accept="application/vnd.citationstyles.csl+json")
        csl = json.loads(body)
        return _titles(csl), _years(csl), "doi.org (CSL)"
    time.sleep(PAUSE)
    body = fetch(f"https://doi.org/api/handles/{quoted}")
    if json.loads(body).get("responseCode") == 1:
        return [], [], "doi.org handle"
    raise Missing("not in the DOI handle system")


ATOM = "{http://www.w3.org/2005/Atom}"


def resolve_arxiv(ids: Sequence[str]) -> dict[str, tuple[str, str]]:
    """Title and year of each arXiv ID that exists. Raises Unreachable."""
    query = urllib.parse.urlencode({"id_list": ",".join(ids), "max_results": len(ids)})
    body = fetch(f"https://export.arxiv.org/api/query?{query}", accept="application/atom+xml")
    out: dict[str, tuple[str, str]] = {}
    for entry in ET.fromstring(body).iter(f"{ATOM}entry"):
        link = entry.findtext(f"{ATOM}id") or ""
        title = re.sub(r"\s+", " ", entry.findtext(f"{ATOM}title") or "").strip()
        published = (entry.findtext(f"{ATOM}published") or "")[:4]
        match = re.search(r"abs/(.+?)(v\d+)?$", link)
        if match and title and title.lower() != "error":
            out[match.group(1)] = (title, published)
    return out


Resolved = tuple[list[str], list[str], str] | Exception


def _resolve_dois(citations: Sequence[Citation], pause: float) -> dict[str, Resolved]:
    out: dict[str, Resolved] = {}
    for doi in dict.fromkeys(c.identifier.lower() for c in citations if c.kind == "doi"):
        try:
            out[doi] = resolve_doi(doi)
        except (Missing, Unreachable) as exc:
            out[doi] = exc
        time.sleep(pause)
    return out


def _resolve_arxiv_ids(
    citations: Sequence[Citation],
) -> tuple[dict[str, tuple[str, str]], Unreachable | None]:
    ids = list(dict.fromkeys(c.identifier for c in citations if c.kind == "arxiv"))
    found: dict[str, tuple[str, str]] = {}
    error: Unreachable | None = None
    for i in range(0, len(ids), 50):
        try:
            found.update(resolve_arxiv(ids[i : i + 50]))
        except (Unreachable, Missing, ET.ParseError) as exc:
            error = Unreachable(str(exc))
        time.sleep(ARXIV_PAUSE)
    return found, error


def _doi_result(c: Citation, got: Resolved) -> Result:
    if isinstance(got, Missing):
        return Result(c, NOT_FOUND, note=str(got))
    if isinstance(got, Exception):
        return Result(c, UNREACHABLE, note=str(got))
    titles, years, origin = got
    result = judge(c, titles, years)
    result.note = f"{origin}: {result.note}"
    return result


def _arxiv_result(
    c: Citation, found: dict[str, tuple[str, str]], error: Unreachable | None
) -> Result:
    if c.identifier in found:
        title, year = found[c.identifier]
        result = judge(c, [title], [year] if year else [], later_ok=True)
        result.note = f"arXiv: {result.note}"
        return result
    if error is not None:
        return Result(c, UNREACHABLE, note=str(error))
    return Result(c, NOT_FOUND, note="arXiv has no such identifier")


def check(citations: Sequence[Citation], pause: float = PAUSE) -> list[Result]:
    """Resolve each distinct identifier once and judge every citation of it."""
    dois = _resolve_dois(citations, pause)
    found, error = _resolve_arxiv_ids(citations)
    return [
        _doi_result(c, dois[c.identifier.lower()])
        if c.kind == "doi"
        else _arxiv_result(c, found, error)
        for c in citations
    ]


# --------------------------------------------------------------------------
# command line
# --------------------------------------------------------------------------


def report(results: Sequence[Result]) -> str:
    lines = []
    for r in results:
        c = r.citation
        head = f"{r.status:<11} {c.path}:{c.line}  {c.kind}:{c.identifier}"
        lines.append(head)
        if r.registered_title:
            years = "/".join(r.registered_years)
            lines.append(f"            registered: {r.registered_title} ({years})")
        if c.title:
            lines.append(f"            written:    {c.title}")
        if r.note:
            lines.append(f"            {r.note}")
    counts = {
        s: sum(r.status == s for r in results) for s in (OK, MISMATCH, NOT_FOUND, UNREACHABLE)
    }
    summary = ", ".join(f"{n} {s}" for s, n in counts.items())
    lines.append(f"{len(results)} citations: {summary}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="*", help="files or directories (default: the repository)")
    parser.add_argument("--offline", action="store_true", help="list citations, ask no service")
    parser.add_argument("--json", metavar="PATH", help="also write the results as JSON")
    args = parser.parse_args(argv)

    citations = collect(args.paths or DEFAULT_PATHS, Path.cwd() if args.paths else ROOT)
    if args.offline:
        for c in citations:
            print(f"{c.path}:{c.line}  {c.kind}:{c.identifier}")
        print(f"{len(citations)} citations")
        return 0
    results = check(citations)
    print(report(results))
    if args.json:
        Path(args.json).write_text(json.dumps([asdict(r) for r in results], indent=2) + "\n")
    return 1 if any(r.status in (MISMATCH, NOT_FOUND) for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
