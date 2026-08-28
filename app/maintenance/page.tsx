const liveSiteUrl = 'http://106.54.21.252:3000/'

export const metadata = {
  title: '服务迁移提示',
  robots: {
    index: false,
    follow: false,
  },
}

export default function MaintenancePage() {
  return (
    <section className="mx-auto flex min-h-full w-full max-w-2xl items-center px-6 py-16">
      <div className="w-full border-l-2 border-cyan-200 pl-6 sm:pl-8">
        <p className="mb-5 text-sm text-cyan-100">个人主页服务迁移中</p>
        <h1 className="text-3xl font-semibold text-white sm:text-4xl">
          当前服务暂时无法使用
        </h1>
        <p className="mt-5 max-w-xl text-base leading-7 text-gray-200">
          站点已迁移至新地址。请前往新站点继续查看个人主页、作品与博客内容。
        </p>
        <a
          className="mt-8 inline-flex items-center border border-cyan-100/70 bg-cyan-100/10 px-5 py-3 text-sm font-medium text-cyan-50 transition hover:bg-cyan-100/20 focus-visible:outline-cyan-100"
          href={liveSiteUrl}
        >
          进入新站点
        </a>
      </div>
    </section>
  )
}
