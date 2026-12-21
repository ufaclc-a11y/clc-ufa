/** @type {import('next').NextConfig} */

// CSP применяем только в проде: dev-режим Next использует eval для HMR,
// который строгий script-src заблокировал бы.
const isProd = process.env.NODE_ENV === 'production'

const contentSecurityPolicy = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline' https://mc.yandex.ru",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https://mc.yandex.ru https://placehold.co",
  "font-src 'self' data:",
  // wss нужен вебвизору Метрики: без него браузер блокирует mc.yandex.ru/solid.ws
  "connect-src 'self' https://mc.yandex.ru https://mc.yandex.com wss://mc.yandex.ru",
  "frame-src https://yandex.ru https://*.yandex.ru",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'self'",
  "upgrade-insecure-requests",
].join('; ')

const securityHeaders = [
  ...(isProd ? [{ key: 'Content-Security-Policy', value: contentSecurityPolicy }] : []),
  { key: 'X-Content-Type-Options',  value: 'nosniff' },
  { key: 'X-Frame-Options',         value: 'SAMEORIGIN' },
  { key: 'Referrer-Policy',         value: 'strict-origin-when-cross-origin' },
  { key: 'Permissions-Policy',      value: 'camera=(), microphone=(), geolocation=(), interest-cohort=()' },
  { key: 'Strict-Transport-Security', value: 'max-age=63072000; includeSubDomains; preload' },
  { key: 'X-DNS-Prefetch-Control',  value: 'on' },
]

const nextConfig = {
  output: 'standalone',
  // Dev и prod-сборка пишут в РАЗНЫЕ папки, чтобы `next build` (например, запущенный
  // во время работающего `next dev`) не перетирал .next дев-сервера и не ронял его
  // (Cannot find module './vendor-chunks/...'). Деплой всегда prod → .next.
  // NEXT_DIST_DIR — деплой собирает в отдельную папку и подменяет .next атомарно.
  distDir: process.env.NEXT_DIST_DIR || (isProd ? '.next' : '.next-dev'),
  poweredByHeader: false,          // убирает X-Powered-By: Next.js
  images: {
    formats: ['image/avif', 'image/webp'],
    deviceSizes: [640, 750, 828, 1080, 1200, 1920],
  },
  async headers() {
    return [
      {
        source: '/(.*)',
        headers: securityHeaders,
      },
    ]
  },
  async redirects() {
    return [
      // Единый публичный хост; localhost остаётся доступен для проверки.
      {
        source: '/:path*',
        has: [{ type: 'host', value: 'www.clc-ufa.ru' }],
        destination: 'https://clc-ufa.ru/:path*',
        permanent: true,
      },
      {
        source: '/:path*',
        has: [
          { type: 'host', value: 'clc-ufa.ru' },
          { type: 'header', key: 'x-forwarded-proto', value: 'http' },
        ],
        destination: 'https://clc-ufa.ru/:path*',
        permanent: true,
      },
      { source: '/portfolio/shkatulki-fanera', destination: '/portfolio/koroba-fanera', permanent: true },
      { source: '/services/gravirovka-nemetalah', destination: '/services/gravirovka-na-nemetalah', permanent: true },
      { source: '/wtf',                 destination: '/fonts',                    permanent: true },
      { source: '/laser-rez',           destination: '/services/lazernaya-rezka', permanent: true },
      { source: '/lazer-rez-fanera',    destination: '/services/lazernaya-rezka', permanent: true },
      { source: '/lazer-rez-acril',     destination: '/services/lazernaya-rezka', permanent: true },
      { source: '/lazer-rez-trafaret',  destination: '/services/lazernaya-rezka', permanent: true },
      { source: '/uv-print-medali',     destination: '/services/uf-pechat',       permanent: true },
      { source: '/uv-print-acrill',     destination: '/services/uf-pechat',       permanent: true },
      { source: '/contact',                      destination: '/contacts',                  permanent: true },
      { source: '/services/izgotovlenie-izdelij', destination: '/products',                   permanent: true },
      { source: '/products/detali-b2b',           destination: '/b2b',                        permanent: true },
      { source: '/products/heshteги',              destination: '/products/kheshtegi',         permanent: true },
      // Кириллица приходит в HTTP pathname в percent-encoded виде.
      { source: '/products/heshte%D0%B3%D0%B8', destination: '/products/kheshtegi', permanent: true },

      // Точные старые адреса из GSC: только установленные смысловые замены.
      // Не перенаправляем весь /store/tproduct/*: у части товаров неизвестен вариант.
      { source: '/store/tproduct/952054505002-gerb-adigeya-nastennaya-dekoratsiya', destination: '/shop/gerb-adygeya-nastennaya-dekoratsiya', permanent: true },
      { source: '/store/tproduct/gravirovka-na-metalle-kulon', destination: '/products/kulony', permanent: true },
      { source: '/store/tproduct/841167501082-dekorativnii-serf-chanel-bel-75h235h06-s', destination: '/shop/dekorativnyj-serf-chanel-bel-75kh23-5kh0-6-sm', permanent: true },
      { source: '/store/tproduct/108051230562-dekorativnii-serf-dlya-interera-chernii', destination: '/shop/dekorativnyj-serf-dlya-interera-chernyj-75kh23-5kh0-6-sm-1-sht', permanent: true },
      { source: '/store/tproduct/984703768372-panno-znaki-urbanart-disrup-50h50sm-mdf', destination: '/shop/panno-znaki-urbanart-disrup-50kh50sm-mdf', permanent: true },
      { source: '/store/tproduct/869103267242-gerb-rossii-na-stenu', destination: '/shop/gerb-rossii-na-stenu', permanent: true },
      { source: '/store/tproduct/324953532812-panno-znaki-urbanart-no-mercy-black-50h5', destination: '/shop/panno-znaki-urbanart-no-mercy-black-50kh50sm-mdf', permanent: true },
      { source: '/graverovka-na-metalle-medallyah', destination: '/products/medali', permanent: true },
      { source: '/graverovka-na-metalle-nozh', destination: '/products/nozhi-gravir', permanent: true },
      { source: '/graverovka-na-metalle-zhetony', destination: '/products/zhetony', permanent: true },

      // ── Старый сайт: каталог и изготовление изделий ──
      { source: '/store',                          destination: '/products',                   permanent: true },
      { source: '/izgotovlenie-izdelii',           destination: '/products',                   permanent: true },
      { source: '/izgotovlenie-izdelii-organajzery',              destination: '/products/organajzery', permanent: true },
      { source: '/izgotovlenie-izdelii-kormushki',               destination: '/products/kormushki',   permanent: true },
      { source: '/izgotovlenie-izdelii-kopilki',                 destination: '/products/kopilki',     permanent: true },
      { source: '/izgotovlenie-izdelii-medalnica',               destination: '/products/medalnitsy',  permanent: true },
      { source: '/izgotovlenie-izdelii-zagotovkidlyatvorchestva', destination: '/products/zagotovki',   permanent: true },
      { source: '/izgotovlenie-izdelii-chasy',                   destination: '/products/chasy',       permanent: true },
      { source: '/izgotovlenie-izdelii-vyveski',                 destination: '/products/vyveski',     permanent: true },
      { source: '/izgotovlenie-izdelii-klyuchnica',              destination: '/products/klyuchnitsy', permanent: true },
      { source: '/acril-klishe',                   destination: '/products/akril-klishe',      permanent: true },
      { source: '/signposts',                      destination: '/products/tablichki',         permanent: true },
      { source: '/shildiki',                       destination: '/products/shildiki-abs',      permanent: true },

      // ── Старый сайт: лазерная резка ──
      { source: '/lazer-rez-karton',     destination: '/services/lazernaya-rezka', permanent: true },
      { source: '/lazer-rez-nomerki',    destination: '/products/nomera',          permanent: true },
      { source: '/lazer-rez-menuholder', destination: '/products/tejbl-tenty',     permanent: true },
      { source: '/lazer-rez-breloki',    destination: '/products/breloki',         permanent: true },
      { source: '/lazer-rez-beidjiki',   destination: '/products/bejdzhi',         permanent: true },
      { source: '/lazer-rez-shkatulki',  destination: '/products/shkatulki',       permanent: true },
      { source: '/lazer-rez-statuetki',  destination: '/products/nagrady',         permanent: true },
      { source: '/lazer-rez-heshtegi',   destination: '/products/kheshtegi',       permanent: true },

      // ── Старый сайт: УФ-печать ──
      { source: '/uv-print',          destination: '/services/uf-pechat', permanent: true },
      { source: '/uv-print-fanera',   destination: '/services/uf-pechat', permanent: true },
      { source: '/uv-print-koja',     destination: '/services/uf-pechat', permanent: true },
      { source: '/uv-print-plastick', destination: '/services/uf-pechat', permanent: true },
      { source: '/uvdtf',             destination: '/products/uv-dtf',    permanent: true },

      // ── Старый сайт: фрезеровка ──
      { source: '/frezer-rez',          destination: '/services/frezernaya-rezka-chpu', permanent: true },
      { source: '/frezer-rez-fanery',   destination: '/services/frezernaya-rezka-chpu', permanent: true },
      { source: '/frezer-rez-mdf',      destination: '/services/frezernaya-rezka-chpu', permanent: true },
      { source: '/frezer-rez-akrila',   destination: '/services/frezernaya-rezka-chpu', permanent: true },
      { source: '/frezer-rez-dereva',   destination: '/services/frezernaya-rezka-chpu', permanent: true },
      { source: '/frezer-rez-pvh',      destination: '/services/frezernaya-rezka-chpu', permanent: true },
      { source: '/frezer-rez-menazhnic', destination: '/products/menazhnitsy',          permanent: true },

      // ── Старый сайт: гравировка на металле ──
      { source: '/gravirovka-na-metalle',           destination: '/services/gravirovka-na-metalle', permanent: true },
      { source: '/gravirovka-na-metalle-zhetony',   destination: '/products/zhetony',        permanent: true },
      { source: '/gravirovka-na-metalle-nozh',      destination: '/products/nozhi-gravir',   permanent: true },
      { source: '/gravirovka-na-metalle-medallyah', destination: '/products/medali',         permanent: true },
      { source: '/gravirovka-na-metalle-termosah',  destination: '/products/termosy-gravir', permanent: true },
      { source: '/gravirovka-na-metalle-kruzhkah',  destination: '/products/kruzhki-gravir', permanent: true },
      { source: '/gravirovka-na-metalle-adresniki', destination: '/products/adresniki',      permanent: true },
      { source: '/gravirovka-na-metalle-kulon',     destination: '/products/kulony',         permanent: true },

      // ── Старый сайт: гравировка на дереве/пластике/коже ──
      { source: '/graver-wood',             destination: '/services/gravirovka-na-nemetalah', permanent: true },
      { source: '/graver-wood-fanera',      destination: '/services/gravirovka-na-nemetalah', permanent: true },
      { source: '/graver-wood-kozhi',       destination: '/services/gravirovka-na-nemetalah', permanent: true },
      { source: '/graver-wood-ekokozhi',    destination: '/services/gravirovka-na-nemetalah', permanent: true },
      { source: '/graver-wood-dereve',      destination: '/services/gravirovka-na-nemetalah', permanent: true },
      { source: '/graver-wood-plastike',    destination: '/services/gravirovka-na-nemetalah', permanent: true },
      { source: '/graver-wood-brelokah',    destination: '/products/breloki',                 permanent: true },
      { source: '/graver-wood-organajzerah', destination: '/products/organajzery',            permanent: true },
      { source: '/graver-wood-menazhnicah', destination: '/products/menazhnitsy',             permanent: true },
    ]
  },
}

module.exports = nextConfig
