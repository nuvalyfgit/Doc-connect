import { NextResponse, type NextRequest } from "next/server";

// Route guard for the portals. The API re-checks every request; this
// only saves people from landing on a page they can't use.
const GUARDS: { test: (p: string) => boolean; cookie: string; login: string }[] = [
  { test: (p) => p.startsWith("/doctor") && !["/doctor/login", "/doctor/join"].includes(p), cookie: "dc_doctor", login: "/doctor/login" },
  { test: (p) => p.startsWith("/admin") && p !== "/admin/login", cookie: "dc_admin", login: "/admin/login" },
  { test: (p) => p.startsWith("/desk") && !["/desk/login", "/desk/join"].includes(p), cookie: "dc_desk", login: "/desk/login" },
  { test: (p) => p.startsWith("/appointments") || p.startsWith("/book") || p === "/family", cookie: "dc_patient", login: "/login" },
];

export function middleware(req: NextRequest) {
  const path = req.nextUrl.pathname;
  const guard = GUARDS.find((g) => g.test(path));
  if (guard && !req.cookies.get(guard.cookie)) {
    const url = req.nextUrl.clone();
    url.pathname = guard.login;
    url.search = `?next=${encodeURIComponent(path + req.nextUrl.search)}`;
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = { matcher: ["/doctor/:path*", "/admin/:path*", "/desk/:path*", "/appointments/:path*", "/book/:path*", "/family"] };
