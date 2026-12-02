# syntax=docker/dockerfile:1

# Node 22 (active LTS). Node 20 reached end-of-life in April 2026 and receives no more
# security fixes (SEC-05). Change this together with NODE_VERSION in both
# .github/workflows files -- split across commits they drift, and CI then passes
# against a runtime this image does not use. Tailwind's 4.x line needs Node >= 20.19.
FROM node:22-alpine AS deps

WORKDIR /app
COPY package.json package-lock.json* ./
# No lockfile in the repo yet, so fall back to `npm install`. Once a lockfile is
# committed, `npm ci` is used instead and builds become reproducible.
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

# ---------------------------------------------------------------- dev
FROM node:22-alpine AS dev

WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
# Source is bind-mounted by docker-compose. WATCHPACK_POLLING makes file watching
# reliable for a Windows host bind mount.
ENV WATCHPACK_POLLING=true \
    NEXT_TELEMETRY_DISABLED=1
EXPOSE 3000
CMD ["npm", "run", "dev"]

# ---------------------------------------------------------------- builder
FROM node:22-alpine AS builder

WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

# Both of these are needed at BUILD time, not just at runtime.
#
# NEXT_PUBLIC_SITE_URL: Next inlines every NEXT_PUBLIC_* variable into the output, so
# without it every canonical URL, Open Graph URL and sitemap entry points at localhost.
#
# API_URL: `rewrites()` in next.config.ts is evaluated at build time and written into
# .next/routes-manifest.json. `next start` serves from that manifest and does not
# re-read the config, so setting API_URL only at runtime bakes the localhost default
# and every /api/* request fails with ECONNREFUSED. Found by running the production
# stack; it is set in both places because lib/server-api.ts reads it at runtime too.
ARG NEXT_PUBLIC_SITE_URL=http://localhost:3000
ENV NEXT_PUBLIC_SITE_URL=$NEXT_PUBLIC_SITE_URL
ARG API_URL=http://backend:8000
ENV API_URL=$API_URL

COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

# ---------------------------------------------------------------- prod
FROM node:22-alpine AS prod

WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1

# Created before the COPYs below so `.next` can be chowned to it as it lands.
RUN addgroup -g 10001 app && adduser -D -u 10001 -G app app

COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/public ./public
COPY --from=builder /app/package.json ./package.json
COPY --from=builder /app/next.config.ts ./next.config.ts

# `.next` is the one directory the server WRITES to, so it is the one that has to be
# owned by the user we drop to. `next start` fills .next/cache at runtime: optimised
# images under cache/images, and `fetch()` results for revalidating pages under
# cache/fetch-cache. Copied as root, every one of those writes failed with
#
#   EACCES: permission denied, mkdir '/app/.next/cache/images'
#
# surfacing as an unhandledRejection from the image optimiser, so every <Image> was
# re-optimised on each request and no page cached its data. Everything else above stays
# root-owned and read-only, which is what we want.
COPY --from=builder --chown=app:app /app/.next ./.next

# Pre-created so the running container never has to mkdir in a directory it may not own
# if a future base image or Dokploy volume mount changes ownership underneath it.
RUN mkdir -p .next/cache/images .next/cache/fetch-cache && chown -R app:app .next

# API_URL is also set at runtime (lib/server-api.ts reads it per request), but the
# /api/* rewrite comes from the build-time value baked into the routes manifest above.
USER app

EXPOSE 3000
CMD ["npm", "run", "start"]
