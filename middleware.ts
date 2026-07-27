import { NextResponse } from 'next/server'
import type { NextRequest } from 'next/server'

export function middleware(request: NextRequest) {
  if (request.nextUrl.pathname === '/daily' || request.nextUrl.pathname === '/daily/') {
    return new NextResponse('Not Found', { status: 404 })
  }

  const token = request.cookies.get('admin-token')?.value
  if (!token) {
    return NextResponse.redirect(new URL('/admin/login', request.url))
  }
  return NextResponse.next()
}

export const config = {
  matcher: ['/daily/:path*', '/admin', '/admin/((?!login).*)'],
}
