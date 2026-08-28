import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'

export function middleware(request: NextRequest) {
  const maintenanceMode =
    process.env.VERCEL_MAINTENANCE_MODE === 'true' ||
    request.nextUrl.hostname.endsWith('.vercel.app')
  if (maintenanceMode && request.nextUrl.pathname !== '/maintenance') {
    return NextResponse.rewrite(new URL('/maintenance', request.url))
  }

  if (request.nextUrl.pathname === '/daily' || request.nextUrl.pathname === '/daily/') {
    return new NextResponse('Not Found', { status: 404 })
  }

  const isProtectedAdminRoute =
    request.nextUrl.pathname === '/admin' ||
    (request.nextUrl.pathname.startsWith('/admin/') &&
      request.nextUrl.pathname !== '/admin/login')

  if (isProtectedAdminRoute) {
    const token = request.cookies.get('admin-token')?.value
    if (!token) {
      return NextResponse.redirect(new URL('/admin/login', request.url))
    }
  }

  return NextResponse.next()
}

export const config = {
  matcher: [
    '/((?!_next/static|_next/image|favicon.ico|icons/|manifest.json|sw.js|workbox-).*)',
  ],
}
