# Stage 1 audit

Five fresh runs passed all 34 tests each. Median wall time was 5.711 s.
See baseline.json for timings and audit.json for independent reproduction steps.

| ID | Priority | Evidence |
| --- | --- | --- |
| A1 | High | A same-size schema edit in one timestamp second left the old default active on reload. |
| A2 | High | A malformed UTF-8 Leanpact report passed via stdin because its invalid byte fell outside the witness. |
| A3 | Medium | Explicit JSON validation accepted NaN in an ignored field. |
| A4 | Low | Unique keys and the required member check make the final missing-key branch redundant. |

Reviewed both test modules. No purge recommended. File and stdin BOM cases
exercise distinct decoding paths. Library and subprocess gate tests cover
different contracts including tuple locations, wire arrays and exit codes.
The single-choice generate type flag is a documented compatibility option.
No sleeps found. Subprocess timeouts bound execution and add no fixed delay.
No source or test edits. Findings await independent review.
