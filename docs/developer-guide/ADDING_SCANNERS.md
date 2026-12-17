# Adding New Security Scanners

New security scanners integrate cleanly across both the native GitHub Actions generator (`github_workflow.py`) and the canonical Security Center parser (`scanning/parsers.py`).

## Integration Checklist

1. **Register Scanner Metadata (`services/api/devsecops/scanning/catalog.py`):**
   - Add scanner slug to `Scanner = Literal[...]` and `LABELS`.
   - Update `selections(evidence, build)` with deterministic repository rules determining which logical phase (`4`, `5`, `6`, `7`) triggers the scanner automatically.
2. **Add Container Definition (`services/api/devsecops/pipelines/github_workflow.py`):**
   - Pin an immutable container tag/digest in `SCANNER_IMAGES`.
   - Add non-bypassable invocation command inside `scanner_steps()` writing `/reports/report.json` + `$report_dir/manifest.json` (`scanner`, `version`, `image_digest`, `subject_digest`).
3. **Add Offline Worker Rule (`services/worker/Dockerfile.scanners` & `scanners.py`):** *(Optional for fixture runs)*
   - Pin binary install in `Dockerfile.scanners` and offline flags (`--metrics=off`, `--offline-scan`, etc.) in `COMMANDS`.
4. **Write Normalized Parser (`services/api/devsecops/scanning/parsers.py`):**
   - Map vendor JSON arrays through `finding(...)`, stripping raw source code and secret literals cleanly (`token()`, `path()`, `number()`, `cwe()`, `identifiers()`).
5. **Re-run Validation (`test_phase4.py` & `test_github_byo.py`):**
   - Assert `actionlint` passes generated workflows and fixture outputs stay inside size (`MAX_REPORT`) and redaction bounds.

