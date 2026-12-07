/** Pippin's mark: Pip, a small red apple who reads (prototype v24). The one drawing for the left bar's brand, the
 *  sign-in page, Pip's messages and the Feed pages (with a book). The browser tab's icon is public/favicon.svg. */
export default function PippinMark({ size = 20, className, book = false }: { size?: number; className?: string; book?: boolean }) {
  return (
    <svg className={`pip${className ? ` ${className}` : ''}`} width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <path d="M32 20C31 15 30 12 27 9" fill="none" stroke="#6b4a2b" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M32 15C35 8 43 6 49 8C46 15 38 18 32 15Z" fill="#79a86a" />
      <path d="M32 20C26 15 12 15 9 28C6 41 13 55 23 57C27 58 29 56 32 56C35 56 37 58 41 57C51 55 58 41 55 28C52 15 38 15 32 20Z" fill="#c4553b" />
      <path d="M15 31C16 25 20 21.5 25 21" fill="none" stroke="#fff" strokeOpacity=".45" strokeWidth="2.6" strokeLinecap="round" />
      <circle cx="25.5" cy="36" r="2.3" fill="#2a1c15" /><circle cx="38.5" cy="36" r="2.3" fill="#2a1c15" />
      <path d="M29 41.5Q32 44 35 41.5" fill="none" stroke="#2a1c15" strokeWidth="1.8" strokeLinecap="round" />
      {book && <>
        <path d="M12 47L32 50.5L32 62L12 58.5Z" fill="#2c5e4a" /><path d="M52 47L32 50.5L32 62L52 58.5Z" fill="#2c5e4a" />
        <path d="M14 46L32 49L32 59.5L14 56.5Z" fill="#fbf6ea" /><path d="M50 46L32 49L32 59.5L50 56.5Z" fill="#efe7d4" />
      </>}
    </svg>
  )
}
