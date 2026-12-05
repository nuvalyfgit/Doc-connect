import { describe, expect, it } from "vitest";
import { haversineKm, parseLatLng, travelMinutes } from "./geo";

describe("travel estimate (review 2.1)", () => {
  it("measures straight-line distance", () => {
    // One degree of latitude is 111.19 km anywhere on the globe.
    expect(haversineKm({ lat: 12, lng: 77 }, { lat: 13, lng: 77 })).toBeCloseTo(111.19, 1);
    expect(haversineKm({ lat: 12.97, lng: 77.59 }, { lat: 12.97, lng: 77.59 })).toBe(0);
  });

  it("turns distance into minutes to allow, rounded up to 5", () => {
    expect(travelMinutes(0)).toBe(5);
    expect(travelMinutes(2)).toBe(15); // 2 km x 1.4 at 20 km/h = 8.4 min, + 5 = 13.4
    expect(travelMinutes(10)).toBe(50);
    expect(travelMinutes(500)).toBe(180);
  });

  it("reads a pin from what a doctor pastes", () => {
    expect(parseLatLng("12.9716, 77.5946")).toEqual({ lat: 12.9716, lng: 77.5946 });
    expect(parseLatLng("https://www.google.com/maps/place/X/@13.0827,80.2707,17z/data=!3m1!4b1!4m6!3m5!1s0x0:0x0!8m2!3d13.0828!4d80.2709")).toEqual({ lat: 13.0828, lng: 80.2709 });
    expect(parseLatLng("https://www.google.com/maps/@13.0827,80.2707,15z")).toEqual({ lat: 13.0827, lng: 80.2707 });
    expect(parseLatLng("https://maps.google.com/?q=19.076,72.8777")).toEqual({ lat: 19.076, lng: 72.8777 });
    expect(parseLatLng("https://maps.app.goo.gl/abc123")).toBeNull();
    expect(parseLatLng("51.5072, -0.1276")).toBeNull(); // London: not in India
    expect(parseLatLng("near the bus stand")).toBeNull();
  });
});
