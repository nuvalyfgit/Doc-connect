# syntax=docker/dockerfile:1

# Node 20: tailwind is pinned to 4.1.x in package.json because 4.3 needs Node 20.19+.
FROM node:20-alpine AS deps

WORKDIR /app
COPY package.json package-lock.json* ./
# No lockfile in the repo yet, so fall back to `npm install`. Once a lockfile is
# committed, `npm ci` is used instead and builds become reproducible.
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

# ---------------------------------------------------------------- dev
FROM node:20-alpine AS dev

WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
# Source is bind-mounted by docker-compose. WATCHPACK_POLLING makes file watching
# reliable for a Windows host bind mount.
ENV WATCHPACK_POLLING=true \
    NEXT_TELEMETRY_DISABLED=1
EXPOSE 3000
CMD ["npm", "run", "dev"]

# ---------------------------------------------------------------- builder
FROM node:20-alpine AS builder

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
FROM node:20-alpine AS prod

WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1

COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/.next ./.next
COPY --from=builder /app/public ./public
COPY --from=builder /app/package.json ./package.json
COPY --from=builder /app/next.config.ts ./next.config.ts

# API_URL is also set at runtime (lib/server-api.ts reads it per request), but the
# /api/* rewrite comes from the build-time value baked into the routes manifest above.
RUN addgroup -g 10001 app && adduser -D -u 10001 -G app app
USER app

EXPOSE 3000
CMD ["npm", "run", "start"]
