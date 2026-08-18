"""
analysis_access.py — Enforcement layer for config-declared data dependencies.

The problem this solves: before this, `analyses_required` in
version1/report_types.json was descriptive only — nothing stopped a section's
packet-builder function from reaching into the full analysis dict and
grabbing something it never declared needing. That's exactly the kind of
silent coupling that breaks "add a report type via config, not code" the
moment someone (future-you, or a teammate) adds a new section and forgets to
update the declaration — it would just work, using undeclared data, until a
report type that genuinely lacks that data hits a mysterious KeyError deep
in a packet builder instead of a clear error at the boundary.

RestrictedAnalysis wraps the full analysis dict and only permits access to
keys explicitly declared allowed. Every context_builder.py packet function
is unmodified — RestrictedAnalysis implements the dict interface
(__getitem__, get, __contains__) so `a["case_volume"]` and `a.get(...)`
inside those functions behave exactly as before UNLESS the key isn't
declared, in which case it raises AnalysisAccessError immediately, with a
message naming both the missing declaration and the section, so the fix
(add the key to that section's analyses_required in report_types.json) is
obvious from the error alone.
"""


class AnalysisAccessError(Exception):
    """Raised when a section's packet builder accesses an analysis key that
    section did not declare in its analyses_required config list."""

    def __init__(self, section_key: str, requested_key: str, allowed_keys: set):
        self.section_key = section_key
        self.requested_key = requested_key
        self.allowed_keys = allowed_keys
        super().__init__(
            f"Section '{section_key}' accessed analysis key '{requested_key}' which is not in "
            f"its declared analyses_required ({sorted(allowed_keys)}). Fix: add '{requested_key}' "
            f"to this section's analyses_required list in report_types.json, or remove the code "
            f"path that reads it if it's not actually needed."
        )


class RestrictedAnalysis(dict):
    """A dict-like view over the full analysis dict that only allows reads
    of explicitly declared keys. Constructed once per section, per report
    generation run."""

    def __init__(self, full_analysis: dict, allowed_keys: set, section_key: str):
        # Only materialize the allowed subset — this also means a bug that
        # tries to iterate all keys (e.g. `for k in a`) sees only the
        # declared subset, not the full analysis, which is the point.
        super().__init__({k: v for k, v in full_analysis.items() if k in allowed_keys})
        self._all_keys = set(full_analysis.keys())
        self._allowed_keys = set(allowed_keys)
        self._section_key = section_key

    def __getitem__(self, key):
        if key not in self._allowed_keys and key in self._all_keys:
            raise AnalysisAccessError(self._section_key, key, self._allowed_keys)
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key not in self._allowed_keys and key in self._all_keys:
            raise AnalysisAccessError(self._section_key, key, self._allowed_keys)
        return super().get(key, default)
