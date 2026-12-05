// Rough travel time from straight-line distance (product review 2.1, the free option).
// Everything here runs in the patient's browser: their position is never sent anywhere.

export type LatLng = { lat: number; lng: number };

/** Great-circle distance in km. */
export function haversineKm(a: LatLng, b: LatLng): number {
  const rad = (d: number) => (d * Math.PI) / 180;
  const dLat = rad(b.lat - a.lat);
  const dLng = rad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

// Roads are rarely straight: about 1.4 times the straight line in Indian cities. Average
// city traffic speed about 20 km/h. Plus 5 minutes to set off and park. Rough by design.
const ROAD_FACTOR = 1.4;
const CITY_KMH = 20;
const OVERHEAD_MIN = 5;

/** Minutes to allow, rounded up to 5, between 5 and 180. */
export function travelMinutes(km: number): number {
  const minutes = (km * ROAD_FACTOR * 60) / CITY_KMH + OVERHEAD_MIN;
  return Math.min(180, Math.max(5, Math.ceil(minutes / 5) * 5));
}

const IN_INDIA = (p: LatLng) => p.lat >= 6 && p.lat <= 37.5 && p.lng >= 68 && p.lng <= 97.5;

/**
 * A map pin from what a doctor pastes: "12.97, 77.59", or a Google Maps link carrying
 * the coordinates (…/@12.97,77.59,17z…, …?q=12.97,77.59, …!3d12.97!4d77.59).
 * Short links (maps.app.goo.gl) carry none, so they return null. Only places in India.
 */
export function parseLatLng(text: string): LatLng | null {
  const s = text.trim();
  const patterns = [
    /!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)/,
    /@(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)/,
    /[?&](?:q|query|ll|destination)=(-?\d+(?:\.\d+)?)(?:,|%2C)\s*(-?\d+(?:\.\d+)?)/i,
    /^(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)$/,
  ];
  for (const re of patterns) {
    const m = s.match(re);
    if (m) {
      const p = { lat: Number(m[1]), lng: Number(m[2]) };
      if (Number.isFinite(p.lat) && Number.isFinite(p.lng) && IN_INDIA(p)) return { lat: Math.round(p.lat * 1e6) / 1e6, lng: Math.round(p.lng * 1e6) / 1e6 };
      return null;
    }
  }
  return null;
}
