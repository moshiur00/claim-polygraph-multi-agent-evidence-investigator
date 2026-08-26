import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const source = fs.readFileSync(new URL("../app/v5-shadow-review/page.tsx", import.meta.url), "utf8");
const workbook = JSON.parse(fs.readFileSync(new URL("../public/v5-stage4p-shadow-adjudication.json", import.meta.url), "utf8"));

test("V5.4p keeps suggestions separate from explicit human and distinct approval", () => {
  assert.match(source, /Accept reviewed adjudication/);
  assert.match(source, /Record distinct approval/);
  assert.match(source, /accepted_by_explicit_action: true/);
  assert.match(source, /independently_reviewed_claim_and_evidence: true/);
  assert.doesNotMatch(source, /human_adjudication: record\.prefilled_suggestion/);
});

test("V5.4p exposes exact evidence and both outcomes", () => {
  assert.match(source, /CURRENT AUTHORITATIVE/);
  assert.match(source, /OBSERVATIONAL CANDIDATE/);
  assert.match(source, /EXACT APPROVED EVIDENCE/);
  assert.match(source, /PRIOR INDEPENDENTLY APPROVED/);
});

test("V5.4p source has 18 complete, development-only prefills", () => {
  assert.equal(workbook.workbook_id, "v5-stage4p-shadow-adjudication-workbook-v1");
  assert.equal(workbook.dataset_role, "development_only");
  assert.equal(workbook.cases.length, 18);
  assert.equal(workbook.external_provider_calls, 0);
  assert.equal(workbook.calibration_accessed, false);
  assert.equal(workbook.held_out_accessed, false);
  for (const record of workbook.cases) {
    assert.equal(record.prefilled_suggestion.counts_as_human_annotation, false);
    assert.equal(record.prefilled_suggestion.model_calls, 0);
    assert.equal(record.human_adjudication, null);
    assert.equal(record.distinct_approval, null);
    assert.ok(record.exact_evidence.length > 0);
    assert.ok(record.prefilled_suggestion.rationale.length >= 40);
  }
});
