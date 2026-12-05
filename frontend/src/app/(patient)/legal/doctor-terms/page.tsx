import { LEGAL_DRAFT, LegalPage } from "@/components/legal";

export const metadata = { title: "Doctor terms", robots: { index: !LEGAL_DRAFT } };

// DRAFT for review by counsel. The telemedicine section follows the Telemedicine
// Practice Guidelines, 2020 (Board of Governors in supersession of the MCI), which are
// part of the Indian Medical Council (Professional Conduct) Regulations, 2002.
export default function DoctorTerms() {
  return (
    <LegalPage title="Doctor terms" updated="5 December 2026">
      <p>
        These terms apply to doctors listed on NuvaLyf DocConnect, operated by [Company legal name] (&ldquo;we&rdquo;). You
        accept them when you submit your profile for verification, in addition to the general terms of use and the privacy
        notice.
      </p>

      <h2>Eligibility and verification</h2>
      <ul>
        <li>You must hold a valid registration with the National Medical Commission, a State Medical Council, the Dental Council or the relevant AYUSH council, and keep it valid while listed.</li>
        <li>Everything you submit (identity, registration, qualifications, facilities) must be true and current. You authorise us to check it against public registers, to ask for documents, and to contact your facility&apos;s reception to confirm you practise there.</li>
        <li>The reception contact you give for a facility must be the facility&apos;s own, not yours.</li>
        <li>We re-check registrations periodically. We may suspend a listing while a question is resolved, and remove it if information is false.</li>
      </ul>

      <h2>Your practice</h2>
      <ul>
        <li>Clinical decisions are yours alone. You remain bound by the Code of Medical Ethics and the professional conduct regulations of your council.</li>
        <li>Keep your sessions and fees up to date, and start on time. Tell waiting patients through DocConnect when you are running late or must close.</li>
        <li>Patients&apos; records seen through DocConnect are confidential: use them only to treat that patient.</li>
      </ul>

      <h2>Video consultations (when enabled)</h2>
      <ul>
        <li>You must follow the Telemedicine Practice Guidelines, 2020, including identifying yourself and the patient at the start, obtaining consent, and recording the consultation in the patient&apos;s record.</li>
        <li>Prescribe only within the Guidelines&apos; lists. <b>Never prescribe Schedule X drugs or substances under the NDPS Act through telemedicine.</b> List A medicines may be prescribed at a first consultation; List B only as a follow-up to an in-person consultation.</li>
        <li>Prescriptions must carry your name, qualification and registration number.</li>
        <li><b>No recording.</b> Do not record audio or video of a consultation or capture the screen, and do not let anyone else do so, without the patient&apos;s explicit consent where the law permits.</li>
        <li>If a video consultation is not appropriate for the patient&apos;s condition, say so and advise an in-person visit.</li>
        <li>Before activating video consultations you will be asked to accept these terms separately and to give bank details for payouts, once online payments are live.</li>
      </ul>

      <h2>Fees and commission</h2>
      <p>
        Bookings made through the DocConnect marketplace carry a commission of [the percentage shown in your dashboard] of
        the consultation fee. Bookings through your own link, walk-ins and QR check-ins carry no commission. We will give
        you [30] days&apos; notice before changing the commission.
      </p>

      <h2>Suspension and leaving</h2>
      <p>
        You may close your listing at any time; booked patients will be told. We may suspend or remove a listing for false
        information, a lapsed registration, repeated no-shows by the doctor, or conduct that puts patients at risk.
      </p>

      <h2>Liability</h2>
      <p>
        You are responsible for the care you provide and should hold professional indemnity insurance. To the extent the law
        allows, we are not liable for clinical outcomes.
      </p>

      <h2>Law and disputes</h2>
      <p>These terms are governed by the laws of India. Courts at [city] have jurisdiction.</p>

      <h2>Contact</h2>
      <p>[doctor support email address] · [Company legal name], [address]</p>
    </LegalPage>
  );
}
