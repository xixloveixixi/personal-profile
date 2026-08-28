# Vercel Maintenance Page Design

## Goal

Keep the existing Vercel URLs usable while the full site runs on the server at `http://106.54.21.252:3000/`.

## Design

- The default `*.vercel.app` deployment hostname always enables maintenance mode. A
  `VERCEL_MAINTENANCE_MODE=true` environment variable also enables it for any
  additional Vercel custom domain.
- Middleware rewrites all page routes to `/maintenance` while preserving the browser URL.
- Static assets, Next internals, and the maintenance route remain available.
- The maintenance page explains the service migration and links to the live server.
- The deployment server does not set the flag, so its application behavior remains unchanged.

## Recovery

Remove the Vercel-hostname check and set `VERCEL_MAINTENANCE_MODE=false` or remove
it from Vercel, then redeploy. The middleware will resume normal routing.
