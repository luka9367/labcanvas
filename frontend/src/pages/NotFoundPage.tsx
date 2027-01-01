import { Link } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'

export default function NotFoundPage() {
  return (
    <div className="mx-auto flex min-h-[70vh] max-w-xl flex-col justify-center px-6 py-16">
      <p className="eyebrow">Error 404</p>
      <h1 className="mt-3 text-4xl font-extrabold tracking-tight text-ink">
        页面不在这里<span className="font-serif font-normal italic text-accent">.</span>
      </h1>
      <p className="mt-4 max-w-md text-[15px] leading-7 text-ink-soft">
        你访问的链接可能已经移动或不存在。回到工作台，继续完成你的下一张图。
      </p>
      <div className="mt-7">
        <Link to="/" className="btn-primary">
          <ArrowLeft className="h-4 w-4" />
          返回工作台
        </Link>
      </div>
    </div>
  )
}
