"use client";

import Link from "next/link";
import { ChangeEvent, useEffect, useMemo, useRef, useState } from "react";

type Span = { start_char: number; end_char: number; quoted_text: string };
type ReviewedEvidenceSpan = Span & { evidence_id: string };
type Evidence = {
  evidence_id: string; title: string; publisher: string; url: string;
  origin_family_id: string; media_type: string; passage: string; passage_span: Span;
};
type Verdict = "supported" | "mostly_supported" | "mixed" | "misleading" |
  "outdated" | "unsupported" | "contradicted" | "unverifiable";
type ReviewRoute = "review_required" | "review_not_required";
type PublicationState = "ready_if_all_other_gates_pass" | "block_pending_review";
type VerificationKind = "not_applicable" | "numerical" | "temporal" | "numerical_and_temporal";
type Annotation = {
  annotator_identity: string; annotated_on: string; claim_span: Span;
  evidence_spans: ReviewedEvidenceSpan[]; origin_family_id: string;
  material_assertions: string[]; expected_verdict: Verdict;
  expected_review_route: ReviewRoute; expected_publication_state: PublicationState;
  slice_tags: string[];
  verification_gold: {
    kind: VerificationKind; expected_state: string | null;
    canonical_claim_facts: string[]; canonical_evidence_facts: string[]; notes: string[];
  };
  notes: string[]; reviewed_claim_span: boolean; reviewed_evidence_spans: boolean;
  reviewed_origin_family: boolean; reviewed_assertion_inventory: boolean;
  reviewed_verdict: boolean; reviewed_route_and_publication: boolean;
};
type Approval = {
  approver_identity: string; approved_on: string; approved: boolean;
  checked_all_annotation_fields: boolean; notes: string[];
};
type PilotCase = {
  case_id: string; split: "development"; topic_domain: string; claim_text: string;
  claim_origin_channel: string; origin_family_id: string; evidence: Evidence[];
  proposal: {
    proposed_claim_span: Span; proposed_evidence_span_ids: string[];
    proposed_material_assertions: string[]; suggested_verdict: Verdict;
    suggested_review_route: ReviewRoute; suggested_publication_state: PublicationState;
    slice_tags: string[]; rationale: string; model_calls: number;
    counts_as_human_annotation: false;
  };
  annotator_identity_prefill: string; distinct_approver_identity_prefill: string;
  human_annotation: Annotation | null; distinct_approval: Approval | null;
};
type Workbook = {
  workbook_id: string; schema_version: number; stage: string; status: string;
  collection_policy: string; cases: PilotCase[];
};

const SOURCE = "/v5-stage4-development-pilot.json";
const STORAGE_KEY = "claim-polygraph-v5-stage4-development-review-v1";
const today = new Date().toISOString().slice(0, 10);
const verdicts: Verdict[] = ["supported", "mostly_supported", "mixed", "misleading", "outdated", "unsupported", "contradicted", "unverifiable"];
const reviewRoutes: ReviewRoute[] = ["review_required", "review_not_required"];
const publicationStates: PublicationState[] = ["ready_if_all_other_gates_pass", "block_pending_review"];
const verificationKinds: VerificationKind[] = ["not_applicable", "numerical", "temporal", "numerical_and_temporal"];
const verificationStates = ["verified", "contradicted", "qualified", "insufficient"];
const reviewChecks: Array<[keyof Annotation, string]> = [
  ["reviewed_claim_span", "Claim span has the correct material scope"],
  ["reviewed_evidence_spans", "Exact evidence spans"],
  ["reviewed_origin_family", "Origin-family assignment"],
  ["reviewed_assertion_inventory", "Material assertion inventory"],
  ["reviewed_verdict", "Expected verdict"],
  ["reviewed_route_and_publication", "Review route and publication state"],
];

const title = (value: string) => value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
const lines = (value: string) => value.split("\n").map((item) => item.trim()).filter(Boolean);
const canonicalClaimSpan = (claimText: string): Span => ({
  start_char: 0,
  end_char: claimText.length,
  quoted_text: claimText,
});

function proposedVerificationKind(record: PilotCase): VerificationKind {
  const numerical = record.proposal.slice_tags.includes("numerical");
  const temporal = record.proposal.slice_tags.includes("temporal_status");
  if (numerical && temporal) return "numerical_and_temporal";
  if (numerical) return "numerical";
  if (temporal) return "temporal";
  return "not_applicable";
}

function proposedVerificationState(verdict: Verdict, kind: VerificationKind) {
  if (kind === "not_applicable") return "not_required";
  if (verdict === "supported" || verdict === "mostly_supported") return "verified";
  if (verdict === "contradicted") return "contradicted";
  if (verdict === "mixed" || verdict === "misleading" || verdict === "outdated") return "qualified";
  return "insufficient";
}

function makeDraft(record: PilotCase): Annotation {
  const kind = proposedVerificationKind(record);
  const verificationNote = kind === "not_applicable"
    ? "No material numerical or temporal assertion is proposed for this case."
    : `Review the proposed ${title(kind)} facts against the exact claim and evidence spans.`;
  return {
    annotator_identity: record.annotator_identity_prefill,
    annotated_on: today,
    claim_span: canonicalClaimSpan(record.claim_text),
    evidence_spans: record.evidence
      .filter((item) => record.proposal.proposed_evidence_span_ids.includes(item.evidence_id))
      .map((item) => ({ evidence_id: item.evidence_id, ...item.passage_span })),
    origin_family_id: record.origin_family_id,
    material_assertions: [...record.proposal.proposed_material_assertions],
    expected_verdict: record.proposal.suggested_verdict,
    expected_review_route: record.proposal.suggested_review_route,
    expected_publication_state: record.proposal.suggested_publication_state,
    slice_tags: [...record.proposal.slice_tags],
    verification_gold: {
      kind,
      expected_state: proposedVerificationState(record.proposal.suggested_verdict, kind),
      canonical_claim_facts: kind === "not_applicable" ? [] : [...record.proposal.proposed_material_assertions],
      canonical_evidence_facts: kind === "not_applicable" ? [] : record.evidence.map((item) => item.passage),
      notes: [verificationNote],
    },
    notes: [record.proposal.rationale],
    reviewed_claim_span: false,
    reviewed_evidence_spans: false,
    reviewed_origin_family: false,
    reviewed_assertion_inventory: false,
    reviewed_verdict: false,
    reviewed_route_and_publication: false,
  };
}

function prefillWorkbook(workbook: Workbook): Workbook {
  return {
    ...workbook,
    cases: workbook.cases.map((record) => {
      const prepared = makeDraft(record);
      const existing = record.human_annotation;
      if (!existing) return { ...record, human_annotation: prepared };
      return {
        ...record,
        human_annotation: {
          ...prepared,
          ...existing,
          claim_span: canonicalClaimSpan(record.claim_text),
          notes: existing.notes.length ? existing.notes : prepared.notes,
          verification_gold: {
            ...prepared.verification_gold,
            ...existing.verification_gold,
            notes: existing.verification_gold.notes.length
              ? existing.verification_gold.notes
              : prepared.verification_gold.notes,
          },
        },
      };
    }),
  };
}

function isAnnotated(record: PilotCase) {
  const item = record.human_annotation;
  return Boolean(item && reviewChecks.every(([key]) => item[key] === true));
}

function problems(record: PilotCase) {
  const issues: string[] = [];
  const item = record.human_annotation;
  if (!item) return ["Human annotation not started"];
  if (!item.annotator_identity.trim()) issues.push("Annotator identity missing");
  if (!item.annotated_on) issues.push("Annotation date missing");
  if (
    item.claim_span.start_char !== 0
    || item.claim_span.end_char !== record.claim_text.length
    || item.claim_span.quoted_text !== record.claim_text
  ) issues.push("Claim span must cover the complete benchmark claim");
  if (!item.material_assertions.length) issues.push("Material assertion inventory empty");
  if (item.origin_family_id !== record.origin_family_id) issues.push("Origin family differs from collected family");
  for (const span of item.evidence_spans) {
    const evidence = record.evidence.find((candidate) => candidate.evidence_id === span.evidence_id);
    if (!evidence || evidence.passage.slice(span.start_char, span.end_char) !== span.quoted_text) issues.push(`Evidence span invalid: ${span.evidence_id}`);
  }
  if (!item.evidence_spans.length) issues.push("No evidence span selected");
  if (item.verification_gold.kind === "not_applicable") {
    if (item.verification_gold.canonical_claim_facts.length || item.verification_gold.canonical_evidence_facts.length) issues.push("Non-applicable verification must omit canonical facts");
  } else if (!item.verification_gold.canonical_claim_facts.length || !item.verification_gold.canonical_evidence_facts.length) {
    issues.push("Applicable verification requires claim and evidence facts");
  }
  for (const [key, label] of reviewChecks) if (item[key] !== true) issues.push(`${label} not confirmed`);
  const approval = record.distinct_approval;
  if (!approval?.approved || !approval.checked_all_annotation_fields) issues.push("Distinct approval incomplete");
  if (approval && approval.approver_identity.trim().toLowerCase() === item.annotator_identity.trim().toLowerCase()) issues.push("Approver must be distinct");
  return issues;
}

function downloadJson(name: string, payload: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" }));
  const anchor = document.createElement("a");
  anchor.href = url; anchor.download = name; anchor.click(); URL.revokeObjectURL(url);
}

export default function V5AnnotationStudio() {
  const [workbook, setWorkbook] = useState<Workbook | null>(null);
  const [selectedId, setSelectedId] = useState("V5-DEV-001");
  const [filter, setFilter] = useState<"all" | "pending" | "problems">("all");
  const [query, setQuery] = useState("");
  const [message, setMessage] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  async function loadSource(reset = false) {
    try {
      if (!reset) {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved) { setWorkbook(prefillWorkbook(JSON.parse(saved) as Workbook)); return; }
      }
      const response = await fetch(SOURCE, { cache: "no-store" });
      if (!response.ok) throw new Error("The V5.4 workbook is unavailable.");
      const loaded = await response.json() as Workbook;
      if (loaded.workbook_id !== "v5-stage4-development-pilot-workbook-v1" || loaded.cases.length !== 40) throw new Error("This is not the frozen 40-case V5.4 workbook.");
      setWorkbook(prefillWorkbook(loaded)); setSelectedId(loaded.cases[0].case_id);
      if (reset) localStorage.removeItem(STORAGE_KEY);
    } catch (error) { setMessage(error instanceof Error ? error.message : "The workbook could not be loaded."); }
  }

  useEffect(() => {
    const timer = window.setTimeout(() => { void loadSource(); }, 0);
    return () => window.clearTimeout(timer);
  }, []);
  useEffect(() => { if (workbook) localStorage.setItem(STORAGE_KEY, JSON.stringify(workbook)); }, [workbook]);

  const selected = workbook?.cases.find((item) => item.case_id === selectedId) ?? null;
  const counts = useMemo(() => {
    const cases = workbook?.cases ?? [];
    return {
      annotated: cases.filter(isAnnotated).length,
      approved: cases.filter((item) => item.distinct_approval?.approved && item.distinct_approval.checked_all_annotation_fields).length,
      ready: cases.filter((item) => problems(item).length === 0).length,
    };
  }, [workbook]);
  const visible = useMemo(() => (workbook?.cases ?? []).filter((item) => {
    const matches = `${item.case_id} ${item.claim_text} ${item.topic_domain}`.toLowerCase().includes(query.toLowerCase());
    if (!matches) return false;
    if (filter === "pending") return !isAnnotated(item) || !item.distinct_approval?.approved;
    if (filter === "problems") return problems(item).length > 0;
    return true;
  }), [workbook, query, filter]);

  function updateCase(mutator: (record: PilotCase) => PilotCase) {
    if (!workbook || !selected) return;
    setWorkbook({ ...workbook, status: "awaiting_distinct_approval", cases: workbook.cases.map((item) => item.case_id === selected.case_id ? mutator(item) : item) });
  }
  function ensureDraft(record: PilotCase) { return record.human_annotation ?? makeDraft(record); }
  function patchAnnotation(patch: Partial<Annotation>) {
    updateCase((record) => ({ ...record, human_annotation: { ...ensureDraft(record), ...patch }, distinct_approval: null }));
  }
  function patchVerification(patch: Partial<Annotation["verification_gold"]>) {
    if (!selected) return;
    const draft = ensureDraft(selected);
    patchAnnotation({ verification_gold: { ...draft.verification_gold, ...patch } });
  }
  function updateEvidenceOffset(evidenceId: string, key: "start_char" | "end_char", value: number) {
    if (!selected) return;
    const draft = ensureDraft(selected); const evidence = selected.evidence.find((item) => item.evidence_id === evidenceId);
    if (!evidence) return;
    const evidenceSpans = draft.evidence_spans.map((item) => {
      if (item.evidence_id !== evidenceId) return item;
      const next = { ...item, [key]: value }; next.quoted_text = evidence.passage.slice(next.start_char, next.end_char); return next;
    });
    patchAnnotation({ evidence_spans: evidenceSpans, reviewed_evidence_spans: false });
  }
  function toggleEvidence(evidence: Evidence, checked: boolean) {
    if (!selected) return;
    const draft = ensureDraft(selected);
    const evidenceSpans = checked
      ? [...draft.evidence_spans.filter((item) => item.evidence_id !== evidence.evidence_id), { evidence_id: evidence.evidence_id, ...evidence.passage_span }]
      : draft.evidence_spans.filter((item) => item.evidence_id !== evidence.evidence_id);
    patchAnnotation({ evidence_spans: evidenceSpans, reviewed_evidence_spans: false });
  }
  function beginAnnotation() {
    updateCase((record) => ({ ...record, human_annotation: ensureDraft(record), distinct_approval: null }));
    setMessage("Prefilled fields loaded for human review. Nothing is approved until every confirmation is checked.");
  }
  function confirmAllReviewed() {
    if (!selected) return;
    const draft = ensureDraft(selected);
    updateCase((record) => ({
      ...record,
      human_annotation: {
        ...draft,
        reviewed_claim_span: true,
        reviewed_evidence_spans: true,
        reviewed_origin_family: true,
        reviewed_assertion_inventory: true,
        reviewed_verdict: true,
        reviewed_route_and_publication: true,
      },
      distinct_approval: null,
    }));
    setMessage(`${selected.case_id} marked reviewed. Distinct approval is still required.`);
  }
  function approveCurrent() {
    if (!selected) return;
    const draft = ensureDraft(selected);
    const approvalNotes = [`Independently reviewed all V5.4 annotation fields for ${selected.case_id}.`];
    const annotationIssues = problems({ ...selected, human_annotation: draft, distinct_approval: { approver_identity: selected.distinct_approver_identity_prefill, approved_on: today, approved: true, checked_all_annotation_fields: true, notes: approvalNotes } }).filter((item) => item !== "Distinct approval incomplete");
    if (annotationIssues.length) { setMessage(`Approval blocked: ${annotationIssues.join("; ")}`); return; }
    updateCase((record) => ({ ...record, human_annotation: draft, distinct_approval: { approver_identity: record.distinct_approver_identity_prefill, approved_on: today, approved: true, checked_all_annotation_fields: true, notes: approvalNotes } }));
    setMessage(`${selected.case_id} received distinct approval.`);
  }
  function exportApproved() {
    if (!workbook) return;
    const invalid = workbook.cases.filter((item) => problems(item).length);
    if (invalid.length) { setMessage(`Export blocked: ${invalid.length} case(s) still require annotation or distinct approval.`); return; }
    downloadJson("v5_stage4_development_pilot_workbook_v1_APPROVED.json", { ...workbook, status: "approved" });
    setMessage("Approved V5.4 workbook exported. This records approval but does not execute the development pilot.");
  }
  function importWorkbook(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]; if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const loaded = JSON.parse(String(reader.result)) as Workbook;
        if (loaded.workbook_id !== "v5-stage4-development-pilot-workbook-v1" || loaded.cases.length !== 40) throw new Error("Expected the 40-case V5.4 development workbook.");
        setWorkbook(prefillWorkbook(loaded)); setSelectedId(loaded.cases[0].case_id); setMessage("V5.4 workbook imported with all editable fields prefilled.");
      } catch (error) { setMessage(error instanceof Error ? error.message : "Import failed."); }
    };
    reader.readAsText(file); event.target.value = "";
  }

  if (!workbook) return <main className="v5-review-loading"><p>{message || "Loading the V5.4 development review…"}</p><button onClick={() => void loadSource(true)}>Retry</button></main>;
  const draft = selected ? ensureDraft(selected) : null;
  const caseIssues = selected ? problems(selected) : [];

  return <main className="v5-review-shell">
    <a className="skip-link" href="#v5-review-workspace">Skip to current case</a>
    <header className="v5-review-header">
      <div><span>CLAIM POLYGRAPH · V5.4</span><h1>Benchmark Review Studio</h1><p>Validate broader fact-checking cases before any development evaluation is permitted.</p></div>
      <div className="v5-review-actions"><Link href="/">Return to investigations</Link><button onClick={() => fileRef.current?.click()}>Import</button><button onClick={() => void loadSource(true)}>Reset draft</button><button className="primary" onClick={exportApproved}>Export approved workbook</button><input ref={fileRef} hidden type="file" accept="application/json" onChange={importWorkbook} /></div>
    </header>
    <section className="v5-review-progress" aria-label="Review progress">
      <div><b>{counts.annotated}</b><span>Human annotated</span></div><div><b>{counts.approved}</b><span>Distinctly approved</span></div><div><b>{40 - counts.ready}</b><span>Need attention</span></div>
      <div className="v5-progress-track"><i style={{ width: `${counts.ready / 40 * 100}%` }} /></div>
    </section>
    <div className="v5-integrity-banner"><b>Evaluation remains locked.</b> Prefilled fields remain editable. Human confirmation and distinct approval are required for all 40 cases before export.</div>
    {message && <div className="annotation-message" role="status">{message}<button aria-label="Dismiss notification" onClick={() => setMessage("")}>×</button></div>}
    <div className="v5-review-layout">
      <aside className="v5-case-list" aria-label="Development cases">
        <div className="v5-case-tools"><input aria-label="Search cases" placeholder="Search claim, ID, or domain" value={query} onChange={(event) => setQuery(event.target.value)} /><div>{(["all", "pending", "problems"] as const).map((item) => <button className={filter === item ? "active" : ""} key={item} onClick={() => setFilter(item)}>{title(item)}</button>)}</div><small>{visible.length} of 40 cases</small></div>
        {visible.map((record) => <button key={record.case_id} className={selectedId === record.case_id ? "selected" : ""} onClick={() => setSelectedId(record.case_id)}><span>{record.case_id}<em>{title(record.topic_domain)}</em></span><strong>{record.claim_text}</strong><small className={problems(record).length ? "problem" : "ready"}>{problems(record).length ? `${problems(record).length} item(s) pending` : "Release-ready"}</small></button>)}
      </aside>
      {selected && draft && <section className="v5-case-workspace" id="v5-review-workspace">
        <header><div><span>{selected.case_id} · {title(selected.topic_domain)} · {title(selected.claim_origin_channel)}</span><h2>{selected.claim_text}</h2></div><strong className={caseIssues.length ? "blocked" : "ready"}>{caseIssues.length ? "Review pending" : "Approved"}</strong></header>
        <div className="v5-suggestion"><b>Prefilled review draft—not yet confirmed</b><p>Every editable field has been prepared for review. Correct anything that does not match the claim or retained evidence.</p>{!selected.human_annotation && <button onClick={beginAnnotation}>Start human annotation</button>}</div>
        {caseIssues.length > 0 && <div className="annotation-problems"><b>Before this case can pass</b><ul>{caseIssues.map((item) => <li key={item}>{item}</li>)}</ul></div>}
        <div className="v5-review-columns">
          <section className="v5-evidence-review"><div className="section-heading"><span>RETAINED PUBLIC HTML EVIDENCE</span><small>{selected.evidence.length} passage(s)</small></div>{selected.evidence.map((evidence) => {
            const span = draft.evidence_spans.find((item) => item.evidence_id === evidence.evidence_id);
            return <article key={evidence.evidence_id}><div className="evidence-heading"><label><input type="checkbox" checked={Boolean(span)} onChange={(event) => toggleEvidence(evidence, event.target.checked)} />Use as reviewed evidence</label><a href={evidence.url} target="_blank" rel="noreferrer">Open public source ↗</a></div><span>{evidence.evidence_id} · {evidence.publisher}</span><h3>{evidence.title}</h3><blockquote>{evidence.passage}</blockquote>{span && <div className="annotation-offsets"><label>Start<input type="number" min={0} max={evidence.passage.length} value={span.start_char} onChange={(event) => updateEvidenceOffset(evidence.evidence_id, "start_char", Number(event.target.value))} /></label><label>End<input type="number" min={1} max={evidence.passage.length} value={span.end_char} onChange={(event) => updateEvidenceOffset(evidence.evidence_id, "end_char", Number(event.target.value))} /></label><p>Selected: “{span.quoted_text}”</p></div>}</article>;
          })}</section>
          <section className="v5-decision-form"><div className="section-heading"><span>ANNOTATOR DECISION</span><small>All fields are editable</small></div>
            <div className="annotation-form-grid"><label>Annotator identity<input value={draft.annotator_identity} onChange={(event) => patchAnnotation({ annotator_identity: event.target.value })} /></label><label>Annotation date<input type="date" value={draft.annotated_on} onChange={(event) => patchAnnotation({ annotated_on: event.target.value })} /></label><label>Expected verdict<select value={draft.expected_verdict} onChange={(event) => patchAnnotation({ expected_verdict: event.target.value as Verdict, reviewed_verdict: false })}>{verdicts.map((item) => <option key={item} value={item}>{title(item)}</option>)}</select></label><label>Review route<select value={draft.expected_review_route} onChange={(event) => patchAnnotation({ expected_review_route: event.target.value as ReviewRoute, reviewed_route_and_publication: false })}>{reviewRoutes.map((item) => <option key={item} value={item}>{title(item)}</option>)}</select></label><label>Publication state<select value={draft.expected_publication_state} onChange={(event) => patchAnnotation({ expected_publication_state: event.target.value as PublicationState, reviewed_route_and_publication: false })}>{publicationStates.map((item) => <option key={item} value={item}>{title(item)}</option>)}</select></label><label>Origin family<input value={draft.origin_family_id} onChange={(event) => patchAnnotation({ origin_family_id: event.target.value, reviewed_origin_family: false })} /></label></div>
            <fieldset className="v5-canonical-claim-span"><legend>Exact benchmark claim span</legend><div className="v5-span-status"><strong>Exact character match</strong><span>Complete submitted claim</span></div><div className="annotation-offsets"><label>Start<input type="number" value={0} readOnly /></label><label>End<input type="number" value={selected.claim_text.length} readOnly /></label><p>Selected: “{selected.claim_text}”</p></div><small>The complete submitted claim is the benchmark unit, so its character span is derived automatically and cannot drift. Review compound clauses separately under Material assertions.</small></fieldset>
            <label>Material assertions<textarea value={draft.material_assertions.join("\n")} onChange={(event) => patchAnnotation({ material_assertions: lines(event.target.value), reviewed_assertion_inventory: false })} /></label>
            <label>Benchmark slice tags<textarea value={draft.slice_tags.join("\n")} onChange={(event) => patchAnnotation({ slice_tags: lines(event.target.value), reviewed_assertion_inventory: false })} /></label>
            <fieldset><legend>Numerical and temporal gold</legend><div className="annotation-form-grid"><label>Verification kind<select value={draft.verification_gold.kind} onChange={(event) => { const kind = event.target.value as VerificationKind; patchVerification({ kind, expected_state: kind === "not_applicable" ? "not_required" : "insufficient", canonical_claim_facts: kind === "not_applicable" ? [] : draft.material_assertions, canonical_evidence_facts: kind === "not_applicable" ? [] : selected.evidence.map((item) => item.passage) }); }}>{verificationKinds.map((item) => <option key={item} value={item}>{title(item)}</option>)}</select></label><label>Expected state<select disabled={draft.verification_gold.kind === "not_applicable"} value={draft.verification_gold.expected_state ?? "not_required"} onChange={(event) => patchVerification({ expected_state: event.target.value })}><option value="not_required">Not required</option>{verificationStates.map((item) => <option key={item}>{item}</option>)}</select></label></div>{draft.verification_gold.kind !== "not_applicable" && <><label>Canonical claim facts<textarea value={draft.verification_gold.canonical_claim_facts.join("\n")} onChange={(event) => patchVerification({ canonical_claim_facts: lines(event.target.value) })} /></label><label>Canonical evidence facts<textarea value={draft.verification_gold.canonical_evidence_facts.join("\n")} onChange={(event) => patchVerification({ canonical_evidence_facts: lines(event.target.value) })} /></label></>}</fieldset>
            <label>Annotation notes<textarea placeholder="One note per line" value={draft.notes.join("\n")} onChange={(event) => patchAnnotation({ notes: lines(event.target.value) })} /></label>
            <fieldset className="v5-confirmations"><legend>Human confirmation</legend>{reviewChecks.map(([key, label]) => <label key={String(key)}><input type="checkbox" checked={draft[key] === true} onChange={(event) => patchAnnotation({ [key]: event.target.checked } as Partial<Annotation>)} />{label}</label>)}<button type="button" onClick={confirmAllReviewed}>Confirm all after reviewing this case</button></fieldset>
            <div className="v5-approval"><span>DISTINCT APPROVAL</span><p>The approver must independently inspect the recorded fields. Prefilled identity, date, and notes do not record approval.</p><div className="annotation-form-grid"><label>Approver identity<input value={selected.distinct_approval?.approver_identity ?? selected.distinct_approver_identity_prefill} readOnly /></label><label>Approval date<input type="date" value={selected.distinct_approval?.approved_on ?? today} readOnly /></label></div><label>Approval notes<textarea value={selected.distinct_approval?.notes.join("\n") ?? `Independently reviewed all V5.4 annotation fields for ${selected.case_id}.`} readOnly /></label><button onClick={approveCurrent} disabled={!isAnnotated({ ...selected, human_annotation: draft })}>Record distinct approval</button>{selected.distinct_approval?.approved && <strong>Approved on {selected.distinct_approval.approved_on}</strong>}</div>
          </section>
        </div>
      </section>}
      <aside className="v5-review-summary"><span>PILOT ENVELOPE</span><h2>Development only</h2><dl><div><dt>Cases</dt><dd>40</dd></div><div><dt>Domains</dt><dd>20</dd></div><div><dt>Origin families</dt><dd>20</dd></div><div><dt>Model calls</dt><dd>0</dd></div><div><dt>PDF downloads</dt><dd>0</dd></div></dl><div className="v5-lock-note"><b>Sealed boundaries</b><p>Calibration and held-out data remain unopened. Exporting approval does not authorize evaluation.</p></div></aside>
    </div>
  </main>;
}
