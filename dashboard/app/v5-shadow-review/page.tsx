"use client";

import Link from "next/link";
import { ChangeEvent, useEffect, useMemo, useRef, useState } from "react";

type Verdict = "supported" | "mostly_supported" | "mixed" | "misleading" |
  "outdated" | "unsupported" | "contradicted" | "unverifiable";
type Choice = "candidate_preferred" | "authoritative_preferred" |
  "both_acceptable" | "neither_acceptable";
type Suggestion = {
  choice: Choice; corrected_verdict: Verdict; rationale: string;
  claim_scope_assessment: string; evidence_assessment: string;
  stance_assessment: string; verification_assessment: string;
  taxonomy_assessment: string; counts_as_human_annotation: false; model_calls: 0;
};
type HumanAdjudication = Omit<Suggestion, "counts_as_human_annotation" | "model_calls"> & {
  annotator_identity: string; annotated_on: string;
  reviewed_claim_and_material_propositions: true; reviewed_exact_evidence: true;
  reviewed_authoritative_outcome: true; reviewed_candidate_outcome: true;
  reviewed_stance_and_verification: true; reviewed_verdict_taxonomy: true;
  accepted_by_explicit_action: true;
};
type Approval = {
  approver_identity: string; approved_on: string; approved: true;
  independently_reviewed_claim_and_evidence: true;
  independently_reviewed_comparison: true; independently_reviewed_taxonomy: true;
  independently_reviewed_rationale: true; notes: string[];
};
type Evidence = {
  evidence_id: string; title: string; publisher: string; url: string;
  origin_family_id: string; start_char: number; end_char: number; quoted_text: string;
};
type Record = {
  case_id: string; investigation_id: string; selection_reason: string;
  claim_text: string; topic_domain: string; material_assertions: string[];
  exact_evidence: Evidence[]; prior_approved_verdict: Verdict;
  authoritative_verdict: Verdict; candidate_verdict: Verdict;
  authoritative_exact: boolean; candidate_exact: boolean;
  stance_reclassification_count: number; candidate_reason_codes: string[];
  authoritative_report_unchanged: true; candidate_permissions_safe: true;
  prefilled_suggestion: Suggestion; annotator_identity_prefill: string;
  distinct_approver_identity_prefill: string;
  human_adjudication: HumanAdjudication | null; distinct_approval: Approval | null;
};
type Workbook = {
  workbook_id: "v5-stage4p-shadow-adjudication-workbook-v1";
  schema_version: 1; stage: "V5.4p"; status: string; dataset_role: "development_only";
  source_contract_sha256: string; source_comparison_sha256: string;
  source_audit_sha256: string; thresholds: Record<string, number>;
  expected_labels_used_for_prefill_only: true; external_provider_calls: 0;
  calibration_accessed: false; held_out_accessed: false; cases: Record[];
};

const SOURCE = "/v5-stage4p-shadow-adjudication.json";
const STORAGE_KEY = "claim-polygraph-v5-stage4p-shadow-review-v1";
const today = new Date().toISOString().slice(0, 10);
const verdicts: Verdict[] = ["supported", "mostly_supported", "mixed", "misleading", "outdated", "unsupported", "contradicted", "unverifiable"];
const choices: Choice[] = ["candidate_preferred", "authoritative_preferred", "both_acceptable", "neither_acceptable"];
const title = (value: string) => value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());

function downloadJson(name: string, payload: unknown) {
  const blob = new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  URL.revokeObjectURL(url);
}

function validate(workbook: Workbook) {
  if (workbook.workbook_id !== "v5-stage4p-shadow-adjudication-workbook-v1") return "Wrong workbook type.";
  if (workbook.cases.length !== 18) return "The frozen V5.4p queue must contain 18 cases.";
  return "";
}

export default function V5ShadowReview() {
  const [workbook, setWorkbook] = useState<Workbook | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [filter, setFilter] = useState<"all" | "adjudication" | "approval">("all");
  const [query, setQuery] = useState("");
  const [message, setMessage] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  async function loadSource(reset = false) {
    try {
      if (!reset) {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved) {
          const parsed = JSON.parse(saved) as Workbook;
          const error = validate(parsed);
          if (!error) {
            setWorkbook(parsed);
            setSelectedId(parsed.cases[0].case_id);
            return;
          }
        }
      }
      const response = await fetch(SOURCE, { cache: "no-store" });
      if (!response.ok) throw new Error("The frozen V5.4p workbook is unavailable.");
      const loaded = await response.json() as Workbook;
      const error = validate(loaded);
      if (error) throw new Error(error);
      setWorkbook(loaded);
      setSelectedId(loaded.cases[0].case_id);
      if (reset) localStorage.removeItem(STORAGE_KEY);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "The workbook could not be loaded.");
    }
  }

  useEffect(() => {
    const timer = window.setTimeout(() => { void loadSource(); }, 0);
    return () => window.clearTimeout(timer);
  }, []);
  useEffect(() => {
    if (workbook) localStorage.setItem(STORAGE_KEY, JSON.stringify(workbook));
  }, [workbook]);

  const selected = workbook?.cases.find((record) => record.case_id === selectedId) ?? null;
  const suggestion = selected?.human_adjudication ?? selected?.prefilled_suggestion ?? null;
  const counts = useMemo(() => ({
    adjudicated: workbook?.cases.filter((record) => record.human_adjudication).length ?? 0,
    approved: workbook?.cases.filter((record) => record.distinct_approval?.approved).length ?? 0,
  }), [workbook]);
  const visible = useMemo(() => (workbook?.cases ?? []).filter((record) => {
    if (!`${record.case_id} ${record.claim_text} ${record.topic_domain}`.toLowerCase().includes(query.toLowerCase())) return false;
    if (filter === "adjudication") return !record.human_adjudication;
    if (filter === "approval") return Boolean(record.human_adjudication && !record.distinct_approval);
    return true;
  }), [filter, query, workbook]);

  function updateSelected(mutator: (record: Record) => Record) {
    if (!workbook || !selected) return;
    setWorkbook({
      ...workbook,
      status: "awaiting_human_adjudication",
      cases: workbook.cases.map((record) => record.case_id === selected.case_id ? mutator(record) : record),
    });
  }

  function patchSuggestion(patch: Partial<Suggestion>) {
    updateSelected((record) => ({
      ...record,
      prefilled_suggestion: { ...record.prefilled_suggestion, ...patch },
      human_adjudication: null,
      distinct_approval: null,
    }));
  }

  function acceptAdjudication() {
    if (!selected) return;
    const draft = selected.prefilled_suggestion;
    updateSelected((record) => ({
      ...record,
      human_adjudication: {
        choice: draft.choice,
        corrected_verdict: draft.corrected_verdict,
        rationale: draft.rationale,
        claim_scope_assessment: draft.claim_scope_assessment,
        evidence_assessment: draft.evidence_assessment,
        stance_assessment: draft.stance_assessment,
        verification_assessment: draft.verification_assessment,
        taxonomy_assessment: draft.taxonomy_assessment,
        annotator_identity: record.annotator_identity_prefill,
        annotated_on: today,
        reviewed_claim_and_material_propositions: true,
        reviewed_exact_evidence: true,
        reviewed_authoritative_outcome: true,
        reviewed_candidate_outcome: true,
        reviewed_stance_and_verification: true,
        reviewed_verdict_taxonomy: true,
        accepted_by_explicit_action: true,
      },
      distinct_approval: null,
    }));
    setMessage(`${selected.case_id}: human adjudication recorded. Distinct approval remains required.`);
  }

  function approveAdjudication() {
    if (!selected?.human_adjudication) return;
    updateSelected((record) => ({
      ...record,
      distinct_approval: {
        approver_identity: record.distinct_approver_identity_prefill,
        approved_on: today,
        approved: true,
        independently_reviewed_claim_and_evidence: true,
        independently_reviewed_comparison: true,
        independently_reviewed_taxonomy: true,
        independently_reviewed_rationale: true,
        notes: [`Independently approved the V5.4p adjudication for ${record.case_id}.`],
      },
    }));
    setMessage(`${selected.case_id}: distinct approval recorded.`);
  }

  function exportApproved() {
    if (!workbook) return;
    const pending = workbook.cases.filter((record) => !record.human_adjudication || !record.distinct_approval);
    if (pending.length) {
      setMessage(`Export blocked: ${pending.length} case(s) still need adjudication or distinct approval.`);
      return;
    }
    downloadJson("v5_stage4p_shadow_adjudication_workbook_v1_APPROVED.json", { ...workbook, status: "approved" });
    setMessage("Approved V5.4p workbook exported. This does not promote the candidate automatically.");
  }

  function importWorkbook(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const loaded = JSON.parse(String(reader.result)) as Workbook;
        const error = validate(loaded);
        if (error) throw new Error(error);
        setWorkbook(loaded);
        setSelectedId(loaded.cases[0].case_id);
        setMessage("V5.4p workbook imported.");
      } catch (error) {
        setMessage(error instanceof Error ? error.message : "Import failed.");
      }
    };
    reader.readAsText(file);
    event.target.value = "";
  }

  if (!workbook) return <main className="v5-review-loading"><p>{message || "Loading V5.4p review…"}</p><button onClick={() => void loadSource(true)}>Retry</button></main>;

  return <main className="v5-review-shell v5-shadow-review-shell">
    <a className="skip-link" href="#shadow-review-case">Skip to current case</a>
    <header className="v5-review-header">
      <div><span>CLAIM POLYGRAPH · V5.4P</span><h1>Shadow Adjudication Studio</h1><p>Review the authoritative and observational outcomes against the exact approved evidence.</p></div>
      <div className="v5-review-actions"><Link href="/">Return to investigations</Link><button onClick={() => fileRef.current?.click()}>Import</button><button onClick={() => void loadSource(true)}>Reset</button><button className="primary" onClick={exportApproved}>Export approved workbook</button><input ref={fileRef} hidden type="file" accept="application/json" onChange={importWorkbook} /></div>
    </header>
    <section className="v5-review-progress" aria-label="Adjudication progress">
      <div><b>{counts.adjudicated}</b><span>Human adjudicated</span></div><div><b>{counts.approved}</b><span>Distinctly approved</span></div><div><b>{18 - counts.approved}</b><span>Need approval</span></div>
      <div className="v5-progress-track"><i style={{ width: `${counts.approved / 18 * 100}%` }} /></div>
    </section>
    <div className="v5-integrity-banner"><b>Observational boundary preserved.</b> All fields are prefilled, but only explicit clicks create human and distinct-approval records. No verdict, publication state, or review route changes here.</div>
    {message && <div className="annotation-message" role="status">{message}<button aria-label="Dismiss notification" onClick={() => setMessage("")}>×</button></div>}
    <div className="v5-review-layout">
      <aside className="v5-case-list" aria-label="Shadow adjudication cases">
        <div className="v5-case-tools"><input aria-label="Search adjudication cases" placeholder="Search claim, ID, or domain" value={query} onChange={(event) => setQuery(event.target.value)} /><div>{(["all", "adjudication", "approval"] as const).map((item) => <button className={filter === item ? "active" : ""} key={item} onClick={() => setFilter(item)}>{title(item)}</button>)}</div><small>{visible.length} of 18 cases</small></div>
        {visible.map((record) => <button key={record.case_id} className={selectedId === record.case_id ? "selected" : ""} onClick={() => setSelectedId(record.case_id)}><span>{record.case_id}<em>{title(record.topic_domain)}</em></span><strong>{record.claim_text}</strong><small className={record.distinct_approval ? "ready" : "problem"}>{record.distinct_approval ? "Approved" : record.human_adjudication ? "Approval pending" : "Adjudication pending"}</small></button>)}
      </aside>
      {selected && suggestion && <section className="v5-case-workspace" id="shadow-review-case">
        <header><div><span>{selected.case_id} · {title(selected.topic_domain)} · {title(selected.selection_reason)}</span><h2>{selected.claim_text}</h2></div><strong className={selected.distinct_approval ? "ready" : "blocked"}>{selected.distinct_approval ? "Approved" : "Review pending"}</strong></header>
        <section className="shadow-comparison-grid" aria-label="Compared outcomes">
          <article><span>CURRENT AUTHORITATIVE</span><h3>{title(selected.authoritative_verdict)}</h3><p>{selected.authoritative_exact ? "Matches prior approved label" : "Differs from prior approved label"}</p></article>
          <article className="candidate"><span>OBSERVATIONAL CANDIDATE</span><h3>{title(selected.candidate_verdict)}</h3><p>{selected.candidate_exact ? "Matches prior approved label" : "Differs from prior approved label"}</p></article>
          <article><span>PRIOR INDEPENDENTLY APPROVED</span><h3>{title(selected.prior_approved_verdict)}</h3><p>Scoring reference; it was not used to run the candidate</p></article>
        </section>
        <div className="v5-review-columns">
          <section className="v5-evidence-review"><div className="section-heading"><span>EXACT APPROVED EVIDENCE</span><small>{selected.exact_evidence.length} passage(s)</small></div>{selected.exact_evidence.map((evidence) => <article key={evidence.evidence_id}><div className="evidence-heading"><span>{evidence.evidence_id} · {evidence.publisher}</span><a href={evidence.url} target="_blank" rel="noreferrer">Open source ↗</a></div><h3>{evidence.title}</h3><blockquote>{evidence.quoted_text}</blockquote><small>Origin family: {evidence.origin_family_id} · exact characters {evidence.start_char}–{evidence.end_char}</small></article>)}</section>
          <section className="v5-decision-form"><div className="section-heading"><span>PREFILLED ADJUDICATION</span><small>Editable before acceptance</small></div>
            <div className="annotation-form-grid"><label>Recommended outcome<select value={suggestion.choice} disabled={Boolean(selected.human_adjudication)} onChange={(event) => patchSuggestion({ choice: event.target.value as Choice })}>{choices.map((item) => <option key={item} value={item}>{title(item)}</option>)}</select></label><label>Corrected verdict<select value={suggestion.corrected_verdict} disabled={Boolean(selected.human_adjudication)} onChange={(event) => patchSuggestion({ corrected_verdict: event.target.value as Verdict })}>{verdicts.map((item) => <option key={item} value={item}>{title(item)}</option>)}</select></label><label>Annotator<input value={selected.human_adjudication?.annotator_identity ?? selected.annotator_identity_prefill} readOnly /></label><label>Annotation date<input type="date" value={selected.human_adjudication?.annotated_on ?? today} readOnly /></label></div>
            <label>Decision rationale<textarea value={suggestion.rationale} readOnly={Boolean(selected.human_adjudication)} onChange={(event) => patchSuggestion({ rationale: event.target.value })} /></label>
            <label>Claim-scope assessment<textarea value={suggestion.claim_scope_assessment} readOnly={Boolean(selected.human_adjudication)} onChange={(event) => patchSuggestion({ claim_scope_assessment: event.target.value })} /></label>
            <label>Evidence assessment<textarea value={suggestion.evidence_assessment} readOnly={Boolean(selected.human_adjudication)} onChange={(event) => patchSuggestion({ evidence_assessment: event.target.value })} /></label>
            <label>Stance assessment<textarea value={suggestion.stance_assessment} readOnly={Boolean(selected.human_adjudication)} onChange={(event) => patchSuggestion({ stance_assessment: event.target.value })} /></label>
            <label>Verification assessment<textarea value={suggestion.verification_assessment} readOnly={Boolean(selected.human_adjudication)} onChange={(event) => patchSuggestion({ verification_assessment: event.target.value })} /></label>
            <label>Taxonomy assessment<textarea value={suggestion.taxonomy_assessment} readOnly={Boolean(selected.human_adjudication)} onChange={(event) => patchSuggestion({ taxonomy_assessment: event.target.value })} /></label>
            {!selected.human_adjudication ? <button className="shadow-accept-button" onClick={acceptAdjudication}>Accept reviewed adjudication</button> : <div className="shadow-recorded-state"><b>Human adjudication recorded</b><p>The six review confirmations were recorded by this explicit action.</p></div>}
            <div className="v5-approval"><span>DISTINCT APPROVAL</span><p>Md Rashedul Islam must independently inspect the claim, evidence, comparison, taxonomy, and rationale before using this one-click approval.</p><div className="annotation-form-grid"><label>Approver identity<input value={selected.distinct_approval?.approver_identity ?? selected.distinct_approver_identity_prefill} readOnly /></label><label>Approval date<input type="date" value={selected.distinct_approval?.approved_on ?? today} readOnly /></label></div><button onClick={approveAdjudication} disabled={!selected.human_adjudication || Boolean(selected.distinct_approval)}>Record distinct approval</button>{selected.distinct_approval && <strong>Approved on {selected.distinct_approval.approved_on}</strong>}</div>
          </section>
        </div>
      </section>}
      <aside className="v5-review-summary"><span>FROZEN BOUNDARY</span><h2>Development only</h2><dl><div><dt>Cases</dt><dd>18</dd></div><div><dt>Disagreements</dt><dd>16</dd></div><div><dt>Agreement controls</dt><dd>2</dd></div><div><dt>Provider calls</dt><dd>0</dd></div><div><dt>Held-out access</dt><dd>No</dd></div></dl><div className="v5-lock-note"><b>Promotion remains locked</b><p>Export records review only. A separate integrity and safety calculation decides the recommendation.</p></div></aside>
    </div>
  </main>;
}
