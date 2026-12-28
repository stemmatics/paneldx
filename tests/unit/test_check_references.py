"""The reference checker: extraction and title comparison, without the network."""

from __future__ import annotations

from scripts import check_references as refs


def test_dois_are_cut_at_the_punctuation_that_follows_them():
    text = (
        "see doi:10.1093/ajcp/62.5.707; and (doi:10.1186/1472-6947-11-7).\n"
        "Review 22(2), 117-137. doi:10.1016/0014-2921(83)90077-6.\n"
        "[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.22339487.svg)]\n"
    )
    found = [c.identifier for c in refs.extract(text, "x.md")]
    assert found == [
        "10.1093/ajcp/62.5.707",
        "10.1186/1472-6947-11-7",
        "10.1016/0014-2921(83)90077-6",
        "10.5281/zenodo.22339487",
    ]


def test_arxiv_ids_are_found_in_text_and_versions_dropped():
    text = "ZeroER (arXiv:1908.06049v2) and https://arxiv.org/abs/2403.03208.\n"
    found = [(c.kind, c.identifier) for c in refs.extract(text, "x.md")]
    assert found == [("arxiv", "1908.06049"), ("arxiv", "2403.03208")]


def test_bibtex_entries_carry_their_own_title_and_year():
    text = """
@article{a,
  title   = {{DRAMS}: A Tool to Detect Mixed-Up Samples},
  year    = {2020},
  doi     = {10.1371/journal.pcbi.1007522}
}
@misc{b,
  title         = {Active Statistical Inference},
  year          = {2024},
  eprint        = {2403.03208},
  archivePrefix = {arXiv}
}
"""
    a, b = refs.extract(text, "refs.bib")
    assert (a.kind, a.identifier, a.title, a.year) == (
        "doi",
        "10.1371/journal.pcbi.1007522",
        "DRAMS: A Tool to Detect Mixed-Up Samples",
        "2020",
    )
    assert (b.kind, b.identifier, b.title) == (
        "arxiv",
        "2403.03208",
        "Active Statistical Inference",
    )


def test_a_title_written_before_the_doi_matches():
    text = (
        '"Nosanchuk JS, Gottmann AW. CUMS and delta checks. A systematic approach to quality "\n'
        '"control. Am J Clin Pathol. 1974;62(5):707-712",\n'
        '"https://doi.org/10.1093/ajcp/62.5.707",\n'
    )
    (c,) = refs.extract(text, "sources.py")
    result = refs.judge(c, ["CUMS and Delta Checks: A Systematic Approach to Quality Control"], [])
    assert result.status == refs.OK
    assert result.note == "title matches"


def test_a_wrong_written_title_is_a_mismatch():
    text = (
        "Holzer, H. (1993). Are training subsidies effective? The Michigan experience. "
        "ILR Review, 46, 625-636. doi:10.1177/001979399304600403\n"
    )
    (c,) = refs.extract(text, "x.json")
    result = refs.judge(
        c, ["Are Training Subsidies for Firms Effective? The Michigan Experience"], []
    )
    assert result.status == refs.MISMATCH
    explicit = refs.Citation(
        "doi", c.identifier, "x.bib", 1, title="Are training subsidies useful?"
    )
    assert refs.judge(explicit, ["Some entirely different title here"], []).status == refs.MISMATCH


def test_an_author_year_citation_without_a_title_is_not_a_mismatch():
    (c,) = refs.extract("(Ladenson 1975, doi:10.1093/clinchem/21.11.1648)\n", "x.md")
    result = refs.judge(c, ["Patients as Their Own Controls"], ["1975"])
    assert result.status == refs.OK
    assert "no title written" in result.note


def test_a_bibtex_year_the_registry_does_not_give_is_a_mismatch():
    c = refs.Citation("doi", "10.2139/ssrn.2128793", "x.bib", 1, title="The LBD", year="2002")
    assert refs.judge(c, ["The LBD"], ["2012"]).status == refs.MISMATCH
    # An arXiv preprint cited by the year of its later publication is not.
    late = refs.Citation("arxiv", "1908.06049", "x.bib", 1, title="ZeroER", year="2020")
    assert refs.judge(late, ["ZeroER"], ["2019"], later_ok=True).status == refs.OK


def test_normalise_ignores_case_accents_latex_and_markup():
    assert refs.normalise("Cand{\\`e}s: <i>P</i>-values") == refs.normalise("Candes: P values")
    assert refs.normalise("Gligorić") == "gligoric"
