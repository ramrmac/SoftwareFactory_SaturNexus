# Foundation 1K — Documentation Correction

## Discrepancy

D.O.S. 026 identified that the parser report could be read as attributing the
`256 KiB` file-content limit to the complete agent response. Those are separate
limits.

## Correct value

The complete structured response is limited by:

- Constant: `MAX_RESULT_BYTES`.
- Value: `16,000` bytes.
- Definition: `backend/app/modules/execution_manager/contracts.py`.
- Meaning: maximum UTF-8 byte length of the complete response text.
- Enforcement: `backend/app/modules/development_workflow/service.py`, before
  Markdown unwrapping and JSON parsing.

The `256 KiB` value belongs to `MAX_FILE_BYTES` and applies to an individual
proposed file, not to the complete PI + Ollama response.

## Correction performed

`docs/reports/FOUNDATION-1K-PARSER-FIX-REPORT.md` now states the constant,
value, definition path, byte semantics, and parser usage explicitly. No code,
public contract, migration, historical report, workspace, or database was
changed for this documentation correction.

