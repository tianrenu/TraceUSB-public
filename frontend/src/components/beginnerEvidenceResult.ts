const MAX_ITEMS_PER_GROUP = 3;
const MAX_EVIDENCE_PER_ITEM = 3;
const MAX_FINDING_TEXT_CHARS = 4000;
const MAX_FILENAME_CHARS = 160;

export interface BeginnerEvidenceMetadata {
  case_id: string;
  evidence_id: string;
  original_filename: string;
}

export interface BeginnerFindingSource {
  finding_id: string;
  text: string;
  evidence_refs: readonly string[];
  advisory: boolean;
  confirmed_fact: boolean;
  authority: {
    case_id: string;
    run_id: string;
  };
}

export interface BeginnerFindingsSource {
  case_id: string;
  findings: readonly BeginnerFindingSource[];
}

export interface BeginnerEvidenceReference {
  evidenceId: string;
  filename: string | null;
}

export interface BeginnerEvidenceResultItem {
  findingId: string;
  text: string;
  evidence: BeginnerEvidenceReference[];
}

export interface BeginnerEvidenceResultPresentation {
  confirmed: BeginnerEvidenceResultItem[];
  advisory: BeginnerEvidenceResultItem[];
  confirmedOverflow: number;
  advisoryOverflow: number;
}

export interface BeginnerEvidenceResultInput {
  caseId: string;
  turnCaseId: string;
  runId: string | null | undefined;
  findings: BeginnerFindingsSource | null | undefined;
  evidence: readonly BeginnerEvidenceMetadata[];
}

function boundedFilename(value: string): string | null {
  const normalized = value.trim();
  if (
    !normalized ||
    normalized.length > MAX_FILENAME_CHARS ||
    normalized === "." ||
    normalized === ".." ||
    normalized.includes("/") ||
    normalized.includes("\\") ||
    /[\u0000-\u001f\u007f]/.test(normalized)
  ) {
    return null;
  }
  return normalized;
}

function evidenceFilenameMap(
  caseId: string,
  evidence: readonly BeginnerEvidenceMetadata[]
): Map<string, string | null> {
  const result = new Map<string, string | null>();
  const duplicated = new Set<string>();
  evidence.forEach((item) => {
    if (item.case_id !== caseId) {
      return;
    }
    const evidenceId = item.evidence_id.trim();
    const filename = boundedFilename(item.original_filename);
    if (!evidenceId || duplicated.has(evidenceId)) {
      return;
    }
    if (result.has(evidenceId)) {
      result.set(evidenceId, null);
      duplicated.add(evidenceId);
    } else {
      result.set(evidenceId, filename);
    }
  });
  return result;
}

function projectItem(
  finding: BeginnerFindingSource,
  filenames: Map<string, string | null>
): BeginnerEvidenceResultItem | null {
  const findingId = finding.finding_id.trim();
  const text = finding.text.trim();
  if (!findingId || !text || text.length > MAX_FINDING_TEXT_CHARS) {
    return null;
  }
  const evidenceIds = Array.from(
    new Set(finding.evidence_refs.map((item) => item.trim()).filter(Boolean))
  ).filter((evidenceId) => filenames.has(evidenceId));
  return {
    findingId,
    text,
    evidence: evidenceIds.slice(0, MAX_EVIDENCE_PER_ITEM).map((evidenceId) => ({
      evidenceId,
      filename: filenames.get(evidenceId) ?? null
    }))
  };
}

export function deriveBeginnerEvidenceResult(
  input: BeginnerEvidenceResultInput
): BeginnerEvidenceResultPresentation {
  const empty: BeginnerEvidenceResultPresentation = {
    confirmed: [],
    advisory: [],
    confirmedOverflow: 0,
    advisoryOverflow: 0
  };
  const runId = input.runId?.trim();
  if (
    !runId ||
    input.turnCaseId !== input.caseId ||
    !input.findings ||
    input.findings.case_id !== input.caseId
  ) {
    return empty;
  }

  const filenames = evidenceFilenameMap(input.caseId, input.evidence);
  const confirmed: BeginnerEvidenceResultItem[] = [];
  const advisory: BeginnerEvidenceResultItem[] = [];
  input.findings.findings.forEach((finding) => {
    if (
      finding.authority.case_id !== input.caseId ||
      finding.authority.run_id !== runId
    ) {
      return;
    }
    const item = projectItem(finding, filenames);
    if (!item) {
      return;
    }
    if (
      finding.confirmed_fact === true &&
      finding.advisory === false &&
      item.evidence.length > 0
    ) {
      confirmed.push(item);
      return;
    }
    if (finding.confirmed_fact === false && finding.advisory === true) {
      advisory.push(item);
    }
  });

  return {
    confirmed: confirmed.slice(0, MAX_ITEMS_PER_GROUP),
    advisory: advisory.slice(0, MAX_ITEMS_PER_GROUP),
    confirmedOverflow: Math.max(0, confirmed.length - MAX_ITEMS_PER_GROUP),
    advisoryOverflow: Math.max(0, advisory.length - MAX_ITEMS_PER_GROUP)
  };
}
