// The fictional practice this front end is dressed as. Everything a real
// deployment would pull from its own configuration lives here, in one place.
export const CLINIC = {
  name: 'Riverside Family Practice',
  tagline: 'Pre-appointment check-in',
  doctor: 'Dr. Anita Rao',
  department: 'General Medicine',
  room: 'Consulting Room 4',
  supportLine: '020 7946 0112',
}

// What the patient can label a report as. Free text is allowed too — these are
// only the ones people actually bring, in the order they bring them.
export const REPORT_KINDS = [
  'Blood test',
  'Urine test',
  'X-ray',
  'Ultrasound / scan',
  'MRI / CT',
  'ECG',
  'Discharge summary',
  'Prescription',
  'Other',
]
