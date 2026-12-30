/** Подпись на фото портфолио: все его категории, каждая с новой строки (порядок задан в data/portfolio.ts). */
export function PhotoCategories({ labels }: { labels: string[] }) {
  return (
    <span className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-col gap-1 p-3 text-left text-[8.7px] font-semibold leading-[1.15] text-white sm:text-[9.3px] sm:leading-[1.15]">
      {labels.map(label => <span key={label} className="block">{label}</span>)}
    </span>
  )
}
