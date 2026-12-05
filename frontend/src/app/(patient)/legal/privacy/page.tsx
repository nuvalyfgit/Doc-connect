import { LEGAL_DRAFT, LegalPage } from "@/components/legal";

export const metadata = { title: "Privacy notice", robots: { index: !LEGAL_DRAFT } };

// DRAFT for review by counsel. Structured around the Digital Personal Data Protection
// Act, 2023 (notice, purposes, consent, Data Principal rights, grievance redressal).
export default function Privacy() {
  return (
    <LegalPage title="Privacy notice" updated="5 December 2026">
      <p>
        NuvaLyf DocConnect (&ldquo;DocConnect&rdquo;, &ldquo;we&rdquo;) is operated by [Company legal name], [registered
        address] (the &ldquo;Data Fiduciary&rdquo;). This notice explains what personal data we collect when you use
        DocConnect, why, who we share it with, and the rights you have under the Digital Personal Data Protection Act,
        2023.
      </p>

      <h2>What we collect</h2>
      <ul>
        <li><b>Account details:</b> your name, email address, mobile number and password (stored only as a one-way hash).</li>
        <li><b>Family members you add:</b> their name, relation to you, date of birth and gender.</li>
        <li><b>Bookings and visits:</b> the doctor, clinic, date and time, the reason you give, your place in the queue, and cancellations.</li>
        <li><b>Health information:</b> prescriptions, diagnoses and vitals that your doctor records for a visit booked through DocConnect.</li>
        <li><b>Location, only if you allow it:</b> used on your device to estimate travel time to the clinic. It is not stored on our servers.</li>
        <li><b>Technical data:</b> IP address, browser type and sign-in times, used to keep accounts secure.</li>
        <li><b>For doctors:</b> registration number, council, qualifications, identity and registration documents, facility details and the reception contact used to confirm them.</li>
      </ul>

      <h2>Why we use it</h2>
      <ul>
        <li>To create and secure your account, including confirming your email address.</li>
        <li>To book, change and remind you of appointments, and to show your live place in the queue.</li>
        <li>To let the doctor you book see the information needed to treat you, including your earlier visits with that doctor.</li>
        <li>To verify that doctors and facilities listed on DocConnect are genuine.</li>
        <li>To meet legal obligations, such as keeping medical records for the period the law requires.</li>
      </ul>
      <p>
        We process your data on the basis of your consent, which you give when you create an account and book a visit, and
        for the legitimate uses the Act allows. We do not sell personal data and do not use health information for
        advertising.
      </p>

      <h2>Who we share it with</h2>
      <ul>
        <li><b>The doctor and clinic you book</b>, for that visit.</li>
        <li><b>Service providers</b> who process data on our behalf under contract: hosting ([provider]), email delivery ([provider]), text messages ([provider], when enabled) and video consultations ([provider], when enabled).</li>
        <li><b>Authorities</b>, where the law requires it.</li>
      </ul>

      <h2>Children</h2>
      <p>
        Accounts are for adults. A parent or lawful guardian may add a child (under 18) as a family member and book on their
        behalf; by doing so they give consent for the child&apos;s data to be processed for that purpose, as the Act
        requires.
      </p>

      <h2>How long we keep it</h2>
      <p>
        Account data is kept while your account is open. Medical records are kept for at least [3] years after the last
        visit, or longer where the law requires. Email verification codes are deleted within a day. When retention is no
        longer needed, data is deleted or anonymised.
      </p>

      <h2>Your rights</h2>
      <ul>
        <li>To get a summary of the personal data we hold about you and how it is processed.</li>
        <li>To have inaccurate or incomplete data corrected, and data no longer needed erased (subject to record-keeping law).</li>
        <li>To withdraw consent at any time. This does not affect processing already done, and some services may stop working.</li>
        <li>To nominate someone to exercise these rights if you die or become incapable.</li>
        <li>To have a grievance addressed by us, and then by the Data Protection Board of India.</li>
      </ul>

      <h2>Grievance Officer</h2>
      <p>
        [Name], Grievance Officer, [Company legal name], [address]. Email: [grievance email address]. We respond within
        [30] days.
      </p>

      <h2>Security</h2>
      <p>
        Data is encrypted in transit, passwords are hashed, staff access requires a second factor, and access to health
        records is logged. No system is perfectly secure; if a breach affects you, we will inform you and the Data
        Protection Board as the Act requires.
      </p>

      <h2>Changes</h2>
      <p>We will post changes here and, for material changes, tell you by email before they take effect.</p>
    </LegalPage>
  );
}
