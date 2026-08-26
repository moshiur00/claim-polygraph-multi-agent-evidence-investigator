import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

const source = await readFile(new URL("../app/v5-annotation/page.tsx", import.meta.url), "utf8");
const workbook = JSON.parse(await readFile(new URL("../public/v5-stage4-development-pilot.json", import.meta.url), "utf8"));

test("V5 review studio uses the dedicated broader benchmark contract", () => {
  assert.match(source, /Benchmark Review Studio/);
  assert.match(source, /Numerical and temporal gold/);
  assert.match(source, /Expected verdict/);
  assert.match(source, /Review route/);
  assert.match(source, /Publication state/);
  assert.match(source, /Material assertions/);
  assert.match(source, /Origin family/);
});

test("V5 review studio keeps annotation, approval, and execution boundaries explicit", () => {
  assert.match(source, /Prefilled fields remain editable/);
  assert.match(source, /Human confirmation and distinct approval are required for all 40 cases/);
  assert.match(source, /Exporting approval does not authorize evaluation/);
  assert.match(source, /annotator_identity_prefill/);
  assert.match(source, /distinct_approver_identity_prefill/);
  assert.match(source, /Record distinct approval/);
  assert.match(source, /Confirm all after reviewing this case/);
  assert.match(source, /Approval notes/);
  assert.match(source, /Exact benchmark claim span/);
  assert.match(source, /Exact character match/);
  assert.match(source, /Complete submitted claim/);
  assert.match(source, /claim_span: canonicalClaimSpan\(record\.claim_text\)/);
  assert.match(source, /Claim span has the correct material scope/);
});

test("V5 browser workbook is the frozen zero-call public-HTML development pilot", () => {
  assert.equal(workbook.workbook_id, "v5-stage4-development-pilot-workbook-v1");
  assert.equal(workbook.status, "awaiting_human_annotation");
  assert.equal(workbook.cases.length, 40);
  assert.ok(workbook.cases.every((item) => item.split === "development"));
  assert.ok(workbook.cases.every((item) => item.proposal.model_calls === 0));
  assert.ok(workbook.cases.every((item) => item.evidence.every((evidence) => evidence.media_type === "text/html" && evidence.pdf_downloaded === false)));
  assert.ok(workbook.cases.every((item) => item.human_annotation === null && item.distinct_approval === null));
  assert.ok(workbook.cases.every((item) => item.annotator_identity_prefill === "Md Moshiur Rahman"));
  assert.ok(workbook.cases.every((item) => item.distinct_approver_identity_prefill === "Md Rashedul Islam"));
});
