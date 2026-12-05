import type { Vitals } from "@/lib/vitals";

export type Portal = "patient" | "doctor" | "admin" | "desk";
export type Mode = "in_clinic" | "video";
export type AppointmentStatus = "confirmed" | "checked_in" | "in_consult" | "completed" | "cancelled" | "no_show";

export interface User {
  id: number;
  email: string;
  phone: string | null;
  full_name: string;
  role: "patient" | "doctor" | "clinic_admin" | "super_admin";
  clinic_id: number | null;
  doctor_id?: number | null;
  verification_status?: string | null;
}

export interface Specialty { id: number; name: string; slug: string; blurb: string; doctor_count: number }

export interface Clinic {
  id: number; name: string; address: string; locality: string; city: string; phone: string | null; is_active: boolean;
  /** Map pin set by the doctor (review 2.1); null until then. */
  latitude?: number | null; longitude?: number | null;
  doctor_count?: number;
}

export interface Practice {
  id: number; mode: Mode; fee: number; slot_minutes: number; is_active: boolean; clinic: Clinic | null;
  next_day?: string | null; next_slots?: string[];
  rules?: Rule[];
}

export interface Rule { weekday: number; start_time: string; end_time: string }

export interface Doctor {
  id: number; slug: string | null; name: string; title: string;
  specialty: { id: number; name: string; slug: string };
  experience_years: number; gender: string | null; bio: string; languages: string[];
  registration_no: string; council: string; verification_status: "onboarding" | "pending" | "verified" | "rejected";
  rating: number | null; review_count: number; on_time_pct: number | null; patients_seen: number;
  practices: Practice[];
  next_available?: string | null; min_fee?: number;
  reviews?: { rating: number; comment: string; mode: Mode; created_at: string }[];
  email?: string | null; phone?: string | null; applied_at?: string; is_active?: boolean;
  submitted_at?: string | null; registration_year?: number | null; hpr_id?: string | null;
  identity_method?: string | null; review_note?: string | null; registry_mode?: string; workplaces?: Workplace[];
}

export interface Slot { start: string; end: string; token: number; available: boolean }

export interface Prescription {
  diagnosis: string;
  medicines: { name: string; dosage: string; frequency: string; duration: string; notes: string }[];
  tests: string[]; advice: string; follow_up_date: string | null; updated_at: string | null;
  status?: "draft" | "final"; version?: number; finalized_at?: string | null;
  /** Taken at this visit (review 3.6). Absent on versions shared before vitals existed. */
  vitals?: Vitals;
}

export interface Appointment {
  video?: { consented: boolean; opens_at: string; closes_at: string; can_join: boolean; patient_joined: boolean; doctor_joined: boolean; doctor_no_show: boolean } | null;
  patient_joined_video?: boolean;
  id: number; code: string; status: AppointmentStatus; mode: Mode; source: "online" | "walk_in";
  channel: "marketplace" | "doctor_link" | "clinic"; commission: number; cancel_reason: string | null; can_check_in?: boolean;
  visit_date: string; start_at: string | null; end_at: string | null; token_no: number; fee: number; reason: string;
  checked_in_at: string | null; started_at: string | null; completed_at: string | null; cancelled_at: string | null;
  patient: { id: number; name: string; relation: string };
  clinic: Clinic | null; practice_id: number; has_prescription: boolean;
  review: { rating: number; comment: string } | null;
  doctor?: { id: number; name: string; specialty: string; title: string };
  prescription?: Prescription | null;
  live?: {
    notice: string | null; paused_until: string | null;
    started: boolean; delay_minutes: number; avg_consult_minutes: number; now_serving_token: number | null;
    people_ahead: number; eta: string | null; in_consult: boolean; queue_length: number;
  } | null;
  history?: Appointment[];
}

export interface QueueItem {
  id: number; token_no: number; name: string; status: AppointmentStatus; source: "online" | "walk_in";
  start_at: string | null; reason: string; position: number; eta: string;
  undo_until: string | null; no_show_from: string | null;
}

export interface Queue {
  practice_id: number; visit_date: string; started: boolean; started_at: string | null; ended: boolean;
  closed: boolean; notice: string | null; paused_until: string | null; notice_active: boolean;
  planned_start: string | null; delay_minutes: number; avg_consult_minutes: number;
  now_serving: { id: number; token_no: number; name: string; started_at: string | null; reason: string } | null;
  waiting: QueueItem[]; done_count: number;
  undoable: { id: number; token_no: number; name: string; undo_until: string }[];
}

export interface Profile { id: number; name: string; relation: string; gender: string | null; date_of_birth: string | null }

export interface ClinicQueue {
  practice: Practice;
  doctor: { id: number; name: string; specialty: string; slug: string | null };
  open: boolean; started: boolean; closed: boolean; notice: string | null;
  delay_minutes: number; avg_consult_minutes: number;
  now_serving: number | null;
  next: { token: number; eta: string; here: boolean }[];
  waiting: number; done: number;
}

export interface Inbox {
  unread: number;
  items: { id: number; kind: string; title: string; body: string; link: string | null; read: boolean; created_at: string }[];
}

export type WorkplaceKind = "private_hospital" | "public_hospital" | "clinic";
export interface Doc { id: number; kind: string; filename: string; content_type: string; uploaded_at: string; url: string | null }

export interface Workplace {
  id: number; kind: WorkplaceKind; status: "in_review" | "needs_info" | "verified" | "rejected"; note: string | null;
  state: string; district: string; pincode: string; rohini_id: string | null; ogd_hospital_id: number | null;
  reception_phone: string | null; reception_email: string | null;
  confirm_status: "not_sent" | "sent" | "approved" | "declined" | "expired"; confirm_expires_at: string | null; confirmed_via: string | null;
  /** How the reception's link travels (review 3.1): no SMS yet, so phone-only reaches nobody. */
  link_channel?: "email" | "test" | "none";
  sends_left: number; dev_link: string | null; bookable: boolean; documents: Doc[];
  /** Admin view only: the reception contact is the doctor's own (review 3.10). */
  contact_is_doctors?: boolean;
  clinic: { id: number; name: string; address: string; locality: string; city: string; phone: string | null; latitude?: number | null; longitude?: number | null };
  practice: { id: number; fee: number; slot_minutes: number; is_active: boolean; rules: { weekday: number; start_time: string; end_time: string }[] };
}

export interface Onboarding {
  status: "onboarding" | "pending" | "verified" | "rejected" | "suspended";
  profile: { status: string; note: string | null; system: string | null; digilocker_unavailable: boolean; digilocker_prompt: string | null; appealed: boolean; appeal_note: string | null };
  editable: boolean; registry_mode: string; phone: string | null;
  identity: null | {
    full_name: string; email: string | null; system_of_medicine: string | null; specialty_id: number; specialty: string;
    title: string; registration_no: string; council: string; registration_year: number | null;
    experience_years: number; gender: string | null; languages: string[]; bio: string;
  };
  documents: Doc[]; workplaces: Workplace[]; missing: string[];
}
