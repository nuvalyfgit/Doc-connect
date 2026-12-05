import { LEGAL_DRAFT, LegalPage } from "@/components/legal";

export const metadata = { title: "Terms of use", robots: { index: !LEGAL_DRAFT } };

// DRAFT for review by counsel.
export default function Terms() {
  return (
    <LegalPage title="Terms of use" updated="5 December 2026">
      <p>
        These terms govern your use of NuvaLyf DocConnect, operated by [Company legal name] (&ldquo;we&rdquo;). By creating
        an account or booking a visit you agree to them, and to our privacy notice.
      </p>

      <h2>Not for emergencies</h2>
      <p>
        DocConnect is for booking routine consultations. <b>In a medical emergency, call 112 or 108, or go to the nearest
        hospital.</b> Do not wait for a booked appointment.
      </p>

      <h2>What DocConnect is</h2>
      <p>
        DocConnect lists independent doctors and clinics and lets you book them. We check doctors&apos; registrations and
        facilities before listing them, but the doctor alone is responsible for the medical advice and treatment they give.
        We do not provide medical services ourselves.
      </p>

      <h2>Your account</h2>
      <ul>
        <li>Give accurate details, keep your password private, and tell us if you think someone else has used your account.</li>
        <li>You may add family members and book for them. For a child under 18 you must be their parent or lawful guardian.</li>
        <li>One person, one account. Accounts are for personal use, not for reselling appointments.</li>
      </ul>

      <h2>Bookings, fees and cancellations</h2>
      <ul>
        <li>The fee shown is set by the doctor. Unless stated otherwise, it is paid at the clinic.</li>
        <li>Queue positions and estimated times are estimates. Clinics run late; check your live position before you leave.</li>
        <li>Please cancel visits you cannot attend, so the slot can go to someone else. Repeated no-shows may limit future bookings.</li>
        <li>You cannot hold overlapping appointments for the same person.</li>
      </ul>

      <h2>Acceptable use</h2>
      <p>
        Do not misuse the service: no false bookings, no attempts to access other people&apos;s data, no abuse of doctors or
        staff, and no automated scraping. We may suspend accounts that do.
      </p>

      <h2>Reviews</h2>
      <p>Reviews must be about a visit you actually made, honest, and free of abuse and other people&apos;s personal data.</p>

      <h2>Liability</h2>
      <p>
        To the extent the law allows, we are not liable for the medical advice or treatment given by doctors, or for delays
        at clinics. Nothing in these terms limits rights you have under consumer protection law.
      </p>

      <h2>Law and disputes</h2>
      <p>These terms are governed by the laws of India. Courts at [city] have jurisdiction.</p>

      <h2>Contact</h2>
      <p>[support email address] · [Company legal name], [address]</p>
    </LegalPage>
  );
}
