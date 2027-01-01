interface LogoProps {
  compact?: boolean
  className?: string
}

export default function Logo({ compact = false, className = '' }: LogoProps) {
  return (
    <div className={`inline-flex items-center gap-2.5 ${className}`}>
      <span className="relative inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-[11px] bg-ink shadow-[0_6px_16px_-8px_rgba(20,22,26,0.8)]">
        <svg viewBox="0 0 36 36" className="h-[26px] w-[26px]" aria-hidden="true">
          <g fill="none" stroke="#F7F5F0" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
            <rect x="6" y="7" width="9.5" height="7" rx="2" />
            <rect x="20.5" y="22" width="9.5" height="7" rx="2" />
            <path d="M15.5 10.5h4.2a2.4 2.4 0 0 1 2.4 2.4v7.2" />
            <path d="M20.5 25.5h-4.2a2.4 2.4 0 0 1-2.4-2.4v-7.2" />
          </g>
          <circle cx="27" cy="10" r="2.6" fill="#8FA4FF" />
        </svg>
      </span>
      {!compact && (
        <span className="font-serif text-[27px] leading-none tracking-[-0.01em] text-ink">
          Lab<span className="italic text-accent">Canvas</span>
        </span>
      )}
    </div>
  )
}
