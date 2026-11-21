"use client";

import QRCode from "qrcode";
import { useEffect, useState } from "react";

/** Crisp SVG QR code. `download` saves a print-quality PNG. */
export function QR({ value, size = 200, dark = "#18181b", light = "#ffffff", className }: { value: string; size?: number; dark?: string; light?: string; className?: string }) {
  const [svg, setSvg] = useState("");
  useEffect(() => {
    QRCode.toString(value, { type: "svg", margin: 1, errorCorrectionLevel: "M", color: { dark, light } }).then(setSvg).catch(() => setSvg(""));
  }, [value, dark, light]);
  return <div className={className} style={{ width: size, height: size }} dangerouslySetInnerHTML={{ __html: svg }} aria-label="QR code" role="img" />;
}

export async function downloadQR(value: string, filename: string) {
  const url = await QRCode.toDataURL(value, { width: 1200, margin: 2, errorCorrectionLevel: "M", color: { dark: "#18181b", light: "#ffffff" } });
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
}

export function useOrigin() {
  const [origin, setOrigin] = useState("");
  useEffect(() => setOrigin(window.location.origin), []);
  return origin;
}
