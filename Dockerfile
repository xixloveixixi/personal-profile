FROM node:20-alpine AS deps
WORKDIR /app
# npm registry: default CN mirror (mainland build hosts); override with
# --build-arg NPM_REGISTRY=https://registry.npmjs.org elsewhere.
# npm ci only runs in this stage (builder copies node_modules from here).
ARG NPM_REGISTRY=https://registry.npmmirror.com
COPY package.json package-lock.json ./
RUN npm config set registry "$NPM_REGISTRY" && npm ci

FROM node:20-alpine AS builder
WORKDIR /app
# NEXT_PUBLIC_* is inlined into the browser bundle at build time.
# Default "" => browser uses same-origin /api (production behind nginx).
# Dev compose passes http://localhost:8080 to keep direct backend calls.
ARG NEXT_PUBLIC_API_BASE=""
ENV NEXT_PUBLIC_API_BASE=$NEXT_PUBLIC_API_BASE
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:20-alpine
WORKDIR /app
RUN addgroup -S appgroup && adduser -S appuser -G appgroup
COPY --from=builder --chown=appuser:appgroup /app/.next/standalone ./
COPY --from=builder --chown=appuser:appgroup /app/.next/static ./.next/static
COPY --from=builder --chown=appuser:appgroup /app/public ./public
USER appuser
EXPOSE 3000
CMD ["node", "server.js"]
