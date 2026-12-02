export type BidStatus = "Draft" | "Processing" | "Needs review" | "Completed";
export type BidRecord = {
  id: string; reference: string; title: string; department: string; deadline: string;
  status: BidStatus; vendors: number; updated: string; progress: number;
  documents: { id: string; name: string; size: number; uploadedAt: string }[];
  archivedAt?: string;
};
export type AuditEntry = { id: string; event: string; actor: string; target: string; details: string; createdAt: string };
export type VerificationJob = { id: string; bidId: string; status: "queued"; createdAt: string; message: string };
export type ReviewRecord = { id: string; decision: "Compliant" | "Non-compliant" | "Request clarification"; note: string; reviewer: string; createdAt: string };
// Deprecated presentation adapter, no longer exposed by API routes. Do not use for real procurement data.

const seed: BidRecord[] = [];

type Store = { bids: BidRecord[]; reviews: Map<string, ReviewRecord>; audit: AuditEntry[]; jobs: VerificationJob[] };
const g = globalThis as typeof globalThis & { __procureIQStore?: Store };
export const store = g.__procureIQStore ??= {
  bids: seed,
  reviews: new Map<string, ReviewRecord>(),
  audit: [] as AuditEntry[],
  jobs: [] as VerificationJob[],
};
export function audit(event: string, target: string, details: string, actor = "Workspace user") {
  const entry = { id: crypto.randomUUID(), event, actor, target, details, createdAt: new Date().toISOString() };
  store.audit.unshift(entry);
  return entry;
}
export function jsonError(message: string, status = 400) {
  return Response.json({ error: message }, { status });
}
