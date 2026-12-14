export interface CheatingRiskBand {
  maxRisk: number; // inclusive upper bound of this band on the 0-100 risk scale
  label: string;
  badgeClass: string;
}

// The backend stores integrity_score (0-100, where 100 = clean). Humans see it as CHEATING RISK —
// risk = 100 - integrity_score — so the number reads the intuitive way (0 = clean session, 100 =
// many/serious red flags) under a "Cheating Risk" label. These bands are the inverse of the old
// integrity bands and still mirror the backend's needs_review threshold (integrity < 85 -> risk > 15).
export const CHEATING_RISK_BANDS: CheatingRiskBand[] = [
  { maxRisk: 10, label: "Low risk — no concerns", badgeClass: "badge-approved" },
  { maxRisk: 25, label: "Minor risk", badgeClass: "badge-approved" },
  { maxRisk: 50, label: "Moderate risk — review recommended", badgeClass: "badge-review" },
  { maxRisk: 100, label: "High risk — review required", badgeClass: "badge-declined" },
];

/** Convert the backend integrity_score (100 = clean) into a 0-100 cheating-risk number. */
export function cheatingRiskFromIntegrity(integrityScore: number): number {
  return Math.round(Math.max(0, Math.min(100, 100 - integrityScore)));
}

/** Band (label + badge) for a session's cheating risk, derived from its integrity_score. */
export function getCheatingRiskBand(integrityScore: number): CheatingRiskBand & { risk: number } {
  const risk = cheatingRiskFromIntegrity(integrityScore);
  const band =
    CHEATING_RISK_BANDS.find((b) => risk <= b.maxRisk) ??
    CHEATING_RISK_BANDS[CHEATING_RISK_BANDS.length - 1];
  return { ...band, risk };
}

export interface SeverityBand {
  min: number;
  label: string;
  badgeClass: string;
}

// Flag severity is an open-ended positive number (weight-driven, compounds when signals
// cluster) — not meaningful to HR as a raw float. These bands are calibrated against what
// the fusion engine actually produces: a single moderate signal lands ~2-3, a clustered
// pair ~4-6, a serious standalone signal (e.g. stopped screen-sharing) ~5+.
export const SEVERITY_BANDS: SeverityBand[] = [
  { min: 6, label: "High", badgeClass: "badge-declined" },
  { min: 3, label: "Moderate", badgeClass: "badge-review" },
  { min: 0, label: "Low", badgeClass: "badge-approved" },
];

export function getSeverityBand(severity: number): SeverityBand {
  return SEVERITY_BANDS.find((band) => severity >= band.min) ?? SEVERITY_BANDS[SEVERITY_BANDS.length - 1];
}
