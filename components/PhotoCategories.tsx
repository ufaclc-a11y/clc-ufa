/** Подпись на фото портфолио: все его категории, каждая с новой строки (порядок задан в data/portfolio.ts). */
export function PhotoCategories({ labels }: { labels: string[] }) {
  return (
    <span className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-col gap-1 bg-gradient-to-t from-black/80 via-black/60 via-75% to-transparent px-3 pb-3 pt-10 text-left text-[13px] font-semibold leading-[1.15] text-white [text-shadow:0_1px_3px_rgba(0,0,0,0.6)] sm:text-sm sm:leading-[1.15]">
      {labels.map(label => <span key={label} className="block">{label}</span>)}
    </span>
  )
}
