// Words for the three verification gates, shared by the doctor's onboarding and
// Profile pages so both say the same thing about the same state.

/** Gate I (profile) and gate II (facility) states. */
export const GATE_LABEL: Record<string, string> = {
  draft: "Not submitted",
  in_review: "In review",
  needs_info: "Needs a document",
  verified: "Verified",
  rejected: "Not approved",
  suspended: "Suspended",
};

/** Gate III: the facility's reception confirming the doctor. */
export const LINK_LABEL: Record<string, string> = {
  not_sent: "Not sent",
  sent: "Link sent",
  approved: "Confirmed",
  declined: "Declined",
  expired: "Link expired",
};

export const DOC_LABEL: Record<string, string> = {
  gov_id: "Government ID",
  photo: "Professional photo",
  digilocker_cert: "DigiLocker registration certificate",
  state_cert: "State registration certificate",
  degree_cert: "Degree certificate",
  facility_cert: "Facility certificate or licence",
  letterhead: "Hospital letterhead",
};

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** The StatusPill colour for a gate state. */
export function gatePill(s: string): "verified" | "rejected" | "pending" {
  if (s === "verified" || s === "approved") return "verified";
  if (s === "rejected" || s === "declined" || s === "suspended" || s === "expired") return "rejected";
  return "pending";
}
