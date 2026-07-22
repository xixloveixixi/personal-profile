import Link from 'next/link'

export function Navigation() {
  return (
    <nav className="flex flex-wrap items-center justify-between gap-4 p-4">
      <Link
        href="/"
        className="text-xl font-bold uppercase tracking-wider text-accent-gray"
      >
        axiguagua&apos;s Portfolio
      </Link>
      <div className="ml-auto flex min-w-0 items-center gap-6">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Link href="/about" className="font-medium text-accent-gray ">
            About
          </Link>
          <span className="text-accent-gray">|</span>
          <Link href="/portfolio" className="font-medium text-accent-gray">
            Projects
          </Link>
          <span className="text-accent-gray">|</span>
          <Link href="/blog" className="font-medium text-accent-gray">
            Blog
          </Link>
          <span className="text-accent-gray">|</span>
          <Link href="/daily" className="font-medium text-accent-gray">
            Daily
          </Link>
        </div>
      </div>
    </nav>
  )
}
