"""Which CIP 2020 programs count as which UniBridge major (for search and the "majors" filter).

UniBridge's majors are a short, neutral list members choose from for themselves. Official
programs (IPEDS Completions) are coded with the federal CIP 2020 taxonomy. This crosswalk links
the two so that "universities with Computer Science" can be answered from official data.

Rules:

* Only associate's and bachelor's programs (award levels 3 and 5) link an institution to a major:
  majors are an undergraduate notion. Certificates and graduate programs are shown on the
  university page, but they don't make a university "offer" a major.
* Each major lists either exact 6-digit codes ("11.0701") or a whole 4-digit series ("14.10",
  every electrical engineering code). Choose the narrowest codes that mean the major: a code
  that would put a different subject under a major's name doesn't belong here.
* A major with no unambiguous CIP equivalent isn't mapped ("Arts and Technology"): it never gets
  official links, and members can still choose it for themselves.

Changing this list changes search results. Re-publishing the current release isn't needed:
``refresh_major_links`` rebuilds the links from the published programs.
"""

from __future__ import annotations

from collections.abc import Iterable

UNDERGRADUATE_DEGREE_LEVELS = (3, 5)  # associate's, bachelor's

MAJOR_CIP: dict[str, tuple[str, ...]] = {
    # "Computer and Information Sciences, General" is how many institutions code CS degrees.
    "Computer Science": ("11.0101", "11.0701"),
    "Software Engineering": ("14.0903",),
    "Computer Engineering": ("14.0901", "14.0902", "14.0999"),
    "Electrical Engineering": ("14.10",),
    "Mechanical Engineering": ("14.19",),
    "Aerospace Engineering": ("14.02",),
    "Civil Engineering": ("14.08",),
    "Biomedical Engineering": ("14.05",),
    "Data Science": ("30.70",),
    "Mathematics": ("27.01", "27.03"),
    "Physics": ("40.08",),
    "Chemistry": ("40.05",),
    "Biology": ("26.0101",),
    "Neuroscience": ("26.15",),
    "Psychology": ("42.0101", "42.27"),
    "Economics": ("45.06",),
    "Political Science": ("45.10",),
    # Not banking support (52.0803) or credit management (52.0809): support-services programs.
    "Finance": ("52.0801", "52.0804", "52.0806", "52.0807", "52.0808", "52.0810", "52.0899"),
    # Not 52.0302 Accounting Technology/Technician and Bookkeeping: a technician program.
    "Accounting": ("52.0301", "52.0303", "52.0304", "52.0305", "52.0399"),
    "Business Administration": ("52.0101", "52.0201"),
    "Marketing": ("52.14",),
    "Nursing": ("51.38",),
    "Kinesiology": ("31.0505",),
    # Not Health/Medical Physics (51.2205), Health Services Administration (51.2211) or Patient
    # Safety and Healthcare Quality (51.2213): other fields that CIP files under 51.22.
    "Public Health": (
        "51.2201",
        "51.2202",
        "51.2206",
        "51.2207",
        "51.2208",
        "51.2209",
        "51.2210",
        "51.2212",
        "51.2214",
        "51.2299",
    ),
    # Not 04.0200 Pre-Architecture Studies: preparation for an architecture degree, not one.
    "Architecture": ("04.0201", "04.0202", "04.0299"),
    "Communication": ("09.0100", "09.0101"),
    "English": ("23.0101", "23.1404"),
    "History": ("54.01",),
}


def majors_for(cip_code: str) -> list[str]:
    """The UniBridge majors a 6-digit CIP code counts as (usually none, at most a few)."""
    return [
        major
        for major, codes in MAJOR_CIP.items()
        if any(cip_code == code or (len(code) == 5 and cip_code.startswith(code)) for code in codes)
    ]


def links(programs: Iterable[tuple[str, int]]) -> set[str]:
    """The majors a set of (cip_code, award_level) programs links an institution to."""
    found: set[str] = set()
    for cip_code, award_level in programs:
        if award_level in UNDERGRADUATE_DEGREE_LEVELS:
            found.update(majors_for(cip_code))
    return found
