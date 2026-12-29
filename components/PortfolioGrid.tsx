'use client'

import { useState, useMemo, useEffect, useCallback, useRef } from 'react'
import Image from 'next/image'
import Link  from 'next/link'
import { portfolioItems, portfolioCategories, type PortfolioItem } from '@/data/portfolio'

const PAGE = 24
const HEADER_H = 67 // высота фиксированной шапки, см. components/Header.tsx

type Props = { limit?: number; showFilter?: boolean; defaultCategory?: string }

export function PortfolioGrid({ limit, showFilter = true, defaultCategory = 'all' }: Props) {
  const [active,       setActive]       = useState(defaultCategory)
  const [visible,      setVisible]      = useState(PAGE)
  const [lightboxIdx,  setLightboxIdx]  = useState<number | null>(null)

  const filtered = useMemo(() =>
    active === 'all'
      ? portfolioItems
      : portfolioItems.filter(i => i.category === active),
    [active]
  )

  const items = filtered.slice(0, limit ?? visible)
  const hasMore = !limit && visible < filtered.length

  function changeCategory(id: string) {
    setActive(id)
    setVisible(PAGE)
    const next = new URL(window.location.href)
    if (id === 'all') next.searchParams.delete('cat')
    else next.searchParams.set('cat', id)
    window.history.pushState({}, '', `${next.pathname}${next.search}${next.hash}`)
  }

  useEffect(() => {
    const restoreFromHistory = () => {
      const category = new URL(window.location.href).searchParams.get('cat') ?? 'all'
      if (portfolioCategories.some(item => item.id === category)) {
        setActive(category)
        setVisible(PAGE)
      }
    }
    window.addEventListener('popstate', restoreFromHistory)
    return () => window.removeEventListener('popstate', restoreFromHistory)
  }, [])

  /* ── Мобильный выбор категории ── */
  const topRef = useRef<HTMLDivElement>(null)

  function pickFromSheet(id: string) {
    changeCategory(id)
    // Если лента уже прокручена, новая категория должна открыться с первого фото.
    requestAnimationFrame(() => {
      const top = topRef.current
      if (top && top.getBoundingClientRect().top < HEADER_H) top.scrollIntoView({ block: 'start', behavior: 'instant' })
    })
  }

  /* ── Lightbox helpers ── */
  const lightboxItems = limit ? items : filtered   // навигация по всем отфильтрованным
  const lbTotal = lightboxItems.length

  const openLightbox = useCallback((idx: number) => setLightboxIdx(idx), [])
  const closeLightbox = useCallback(() => setLightboxIdx(null), [])

  const goPrev = useCallback(() =>
    setLightboxIdx(i => i !== null ? (i - 1 + lbTotal) % lbTotal : null), [lbTotal])
  const goNext = useCallback(() =>
    setLightboxIdx(i => i !== null ? (i + 1) % lbTotal : null), [lbTotal])

  useEffect(() => {
    if (lightboxIdx === null) return
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape')      closeLightbox()
      if (e.key === 'ArrowLeft')   goPrev()
      if (e.key === 'ArrowRight')  goNext()
    }
    window.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [lightboxIdx, closeLightbox, goPrev, goNext])

  return (
    <>
      {/* ── Filter buttons ── */}
      {showFilter && <div ref={topRef} className="scroll-mt-[67px] sm:hidden" />}
      {showFilter && <CategorySheet active={active} onPick={pickFromSheet} />}
      {showFilter && (
        <div className="mb-8 hidden flex-wrap gap-2 pb-2 sm:flex" aria-label="Категории портфолио">
          {portfolioCategories.map(cat => {
            const isActive = active === cat.id
            const cls = `inline-flex min-h-11 shrink-0 items-center whitespace-nowrap text-sm px-4 py-2 rounded-full font-semibold transition-[background-color,color,transform] duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FF6B00] focus-visible:ring-offset-2 active:scale-95 ${
              isActive
                ? 'bg-[#C94700] text-white shadow-[0_2px_12px_rgba(141,50,0,0.24)]'
                : 'bg-[#E8E6E0] text-[#514E49] hover:bg-[#1A1A1A] hover:text-white'
            }`
            const badge = <span className={`ml-1.5 text-xs leading-none ${isActive ? 'text-white/80' : 'text-[#5C5852]'}`}>{cat.count}</span>

            if (cat.id === 'all') {
              return (
                <button key="all" onClick={() => changeCategory('all')} className={cls}>
                  {cat.label}{badge}
                </button>
              )
            }
            return (
              <Link
                key={cat.id}
                href={`/portfolio/${cat.id}`}
                onClick={(e) => { e.preventDefault(); changeCategory(cat.id) }}
                className={cls}
              >
                {cat.label}{badge}
              </Link>
            )
          })}
        </div>
      )}

      {/* ── Grid ── */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4">
        {items.map((item, idx) => (
          <PortfolioCard
            key={item.id}
            item={item}
            priority={idx < 8}
            onClick={() => openLightbox(idx)}
          />
        ))}
      </div>

      {items.length === 0 && (
        <div className="text-center py-20 text-[#6E6A64]">
          <p className="font-display text-2xl tracking-wider mb-2">Нет фото в этой категории</p>
        </div>
      )}

      {hasMore && (
        <div className="mt-10 text-center">
          <button
            onClick={() => setVisible(v => v + PAGE)}
            className="px-8 py-3 bg-white border-2 border-[#E8E6E0] text-[#1A1A1A] font-semibold rounded-full hover:border-[#FF6B00] hover:text-[#FF6B00] transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FF6B00]"
          >
            Показать ещё — {Math.min(PAGE, filtered.length - visible)} фото
          </button>
          <p className="mt-3 text-sm text-[#6E6A64]">
            Показано {visible} из {filtered.length}
          </p>
        </div>
      )}

      {/* ── Lightbox ── */}
      {lightboxIdx !== null && (
        <Lightbox
          items={lightboxItems}
          index={lightboxIdx}
          onClose={closeLightbox}
          onPrev={goPrev}
          onNext={goNext}
        />
      )}
    </>
  )
}

/* ── PortfolioCard ── */
function PortfolioCard({ item, priority, onClick }: { item: PortfolioItem; priority?: boolean; onClick: () => void }) {
  return (
    <div className="relative">
    <button
      type="button"
      onClick={onClick}
      className="group relative aspect-square bg-[#1A1A1A] rounded-xl overflow-hidden shadow-[0_2px_16px_rgba(0,0,0,0.18)] hover:shadow-[0_8px_32px_rgba(0,0,0,0.32)] active:scale-[0.98] transition-transform duration-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FF6B00] focus-visible:ring-offset-2 w-full cursor-pointer"
    >
      <Image
        src={item.image}
        alt={item.alt}
        fill
        sizes="(max-width: 640px) 50vw, (max-width: 1024px) 33vw, 25vw"
        className="object-cover transition-transform duration-500 ease-out group-hover:scale-[1.06]"
        priority={priority}
        loading={priority ? 'eager' : 'lazy'}
      />
      <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/10 to-transparent pointer-events-none" />
      {/* Zoom icon on hover */}
      <div className="absolute inset-0 bg-black/20 opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 transition-opacity duration-300 flex flex-col items-end justify-start p-3">
        <svg className="w-6 h-6 text-white/80" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-4.35-4.35M17 11A6 6 0 1 1 5 11a6 6 0 0 1 12 0zm-6-3v6m-3-3h6" />
        </svg>
      </div>
      <div className="absolute bottom-0 left-0 right-0 p-3 text-left">
        <p className="text-white text-sm font-semibold leading-snug">{item.title}</p>
      </div>
    </button>
    {item.case && (
      <Link
        href={`/cases/${item.case.id}`}
        aria-label={`Читать кейс: ${item.case.title}`}
        className="absolute left-2 top-2 z-10 inline-flex min-h-8 items-center rounded-full bg-[#FF6B00] px-3 text-xs font-bold text-white shadow-[0_2px_10px_rgba(0,0,0,0.3)] transition-colors hover:bg-[#C94700] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
      >
        Кейс →
      </Link>
    )}
    </div>
  )
}

/* ── Lightbox modal ── */
function Lightbox({
  items, index, onClose, onPrev, onNext,
}: {
  items: PortfolioItem[]
  index: number
  onClose: () => void
  onPrev: () => void
  onNext: () => void
}) {
  const item = items[index]
  const rootRef  = useRef<HTMLDivElement>(null)
  const touchX   = useRef<number | null>(null)

  // Фокус внутрь диалога при открытии + возврат при закрытии
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null
    rootRef.current?.querySelector<HTMLElement>('[data-lb-close]')?.focus()
    return () => prev?.focus()
  }, [])

  // Простая ловушка фокуса: Tab циклится по кнопкам лайтбокса
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== 'Tab' || !rootRef.current) return
    const focusables = rootRef.current.querySelectorAll<HTMLElement>('button, a[href]')
    if (focusables.length === 0) return
    const first = focusables[0]
    const last  = focusables[focusables.length - 1]
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
  }

  // Свайп влево/вправо на тач-экранах
  const onTouchStart = (e: React.TouchEvent) => { touchX.current = e.touches[0].clientX }
  const onTouchEnd   = (e: React.TouchEvent) => {
    if (touchX.current === null) return
    const dx = e.changedTouches[0].clientX - touchX.current
    touchX.current = null
    if (Math.abs(dx) < 50) return
    if (dx < 0) onNext(); else onPrev()
  }

  return (
    <div
      ref={rootRef}
      role="dialog"
      aria-modal="true"
      aria-label={item.alt}
      className="fixed inset-0 z-[200] flex items-center justify-center"
      style={{ background: 'rgba(10,10,10,0.92)' }}
      onClick={onClose}
      onKeyDown={onKeyDown}
      onTouchStart={onTouchStart}
      onTouchEnd={onTouchEnd}
    >
      {/* Close */}
      <button
        data-lb-close
        onClick={onClose}
        className="absolute top-4 right-4 z-10 w-10 h-10 flex items-center justify-center rounded-full bg-white/10 hover:bg-white/20 text-white transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
        aria-label="Закрыть"
      >
        <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
        </svg>
      </button>

      {/* Counter */}
      <div className="absolute top-4 left-1/2 -translate-x-1/2 text-white/50 text-sm tabular-nums select-none">
        {index + 1} / {items.length}
      </div>

      {/* Prev */}
      <button
        onClick={(e) => { e.stopPropagation(); onPrev() }}
        className="absolute left-2 sm:left-6 z-10 w-11 h-11 flex items-center justify-center rounded-full bg-white/10 hover:bg-white/20 text-white transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
        aria-label="Предыдущее фото"
      >
        <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M15 19l-7-7 7-7" />
        </svg>
      </button>

      {/* Image */}
      <div
        className="relative max-w-[90vw] max-h-[88vh] w-full h-full flex items-center justify-center"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="relative w-full h-full" style={{ maxWidth: '90vw', maxHeight: '88vh' }}>
          <Image
            src={item.image}
            alt={item.alt}
            fill
            sizes="90vw"
            className="object-contain drop-shadow-2xl"
            priority
          />
        </div>
      </div>

      {/* Next */}
      <button
        onClick={(e) => { e.stopPropagation(); onNext() }}
        className="absolute right-2 sm:right-6 z-10 w-11 h-11 flex items-center justify-center rounded-full bg-white/10 hover:bg-white/20 text-white transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
        aria-label="Следующее фото"
      >
        <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
        </svg>
      </button>

      {/* Caption */}
      <div className="absolute bottom-4 left-1/2 flex -translate-x-1/2 flex-col items-center text-white/60 text-sm text-center px-4">
        <span className="select-none">{item.alt}</span>
        {item.case && (
          <Link
            href={`/cases/${item.case.id}`}
            onClick={(e) => e.stopPropagation()}
            className="mt-2 inline-flex min-h-11 items-center rounded-full bg-[#FF6B00] px-5 font-semibold text-white hover:bg-[#C94700] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
          >
            Читать кейс: {item.case.title}
          </Link>
        )}
      </div>
    </div>
  )
}

/* ── Телефон: одна кнопка под шапкой и список всех категорий снизу экрана ── */
function CategorySheet({ active, onPick }: { active: string; onPick: (id: string) => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const current = portfolioCategories.find(c => c.id === active) ?? portfolioCategories[0]

  function open() {
    dialogRef.current?.showModal()
    document.documentElement.style.overflow = 'hidden'
    dialogRef.current?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'nearest' })
  }
  const unlock = () => { document.documentElement.style.overflow = '' }
  useEffect(() => unlock, [])

  return (
    <div className="sticky top-[67px] z-30 -mx-4 mb-4 bg-[#F5F4F0] px-4 py-2 sm:hidden">
      <button
        type="button"
        onClick={open}
        aria-haspopup="dialog"
        className="flex min-h-12 w-full items-center gap-3 rounded-xl border border-[#D5D1C8] bg-white px-4 text-left text-base font-semibold text-[#1A1A1A] shadow-[0_2px_10px_rgba(77,48,20,0.08)] transition-transform duration-150 hover:border-[#C94700] active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FF6B00] focus-visible:ring-offset-2"
      >
        <span className="sr-only">Выбрать категорию. Сейчас: </span>
        <span className="min-w-0 flex-1 truncate">{current.label}</span>
        <span className="text-sm font-medium text-[#5C5852]">{current.count}</span>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#C94700" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
      </button>

      <dialog
        ref={dialogRef}
        aria-labelledby="portfolio-category-title"
        onClose={unlock}
        onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close() }}
        className="bottom-sheet m-0 mt-auto w-full max-w-none rounded-t-2xl bg-white p-0 text-[#1A1A1A] backdrop:bg-black/60"
      >
        <div className="flex max-h-[85dvh] flex-col">
          <div className="flex items-center justify-between border-b border-[#E8E6E0] py-2 pl-4 pr-2">
            <h2 id="portfolio-category-title" className="text-lg font-bold">Категория</h2>
            <button
              type="button"
              onClick={() => dialogRef.current?.close()}
              aria-label="Закрыть"
              className="flex size-11 items-center justify-center rounded-full text-[#514E49] transition-colors hover:bg-[#F5F4F0] active:bg-[#E8E6E0] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FF6B00]"
            >
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
            </button>
          </div>
          <ul className="grid grid-cols-2 gap-2 overflow-y-auto overscroll-contain p-3 pb-[max(12px,env(safe-area-inset-bottom))]">
            {portfolioCategories.map(cat => {
              const isActive = cat.id === current.id
              return (
                <li key={cat.id} className={cat.id === 'all' ? 'col-span-2' : undefined}>
                  <button
                    type="button"
                    aria-current={isActive ? 'true' : undefined}
                    onClick={() => { dialogRef.current?.close(); onPick(cat.id) }}
                    className={`flex h-full min-h-12 w-full items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-[15px] max-[359px]:gap-1 max-[359px]:px-2.5 max-[359px]:text-sm font-semibold leading-tight transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#1A1A1A] ${
                      isActive ? 'bg-[#C94700] text-white' : 'bg-[#F5F4F0] hover:bg-[#E8E6E0] active:bg-[#DDD9D0]'
                    }`}
                  >
                    <span className="min-w-0 [overflow-wrap:anywhere]">{cat.label}</span>
                    <span className={`shrink-0 text-xs font-medium ${isActive ? 'text-white' : 'text-[#5C5852]'}`}>{cat.count}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        </div>
      </dialog>
    </div>
  )
}
