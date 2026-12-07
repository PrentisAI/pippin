// Chat with Pip: a conversation that can branch out into side chats and bring back what helped (/api/chat).

export type ChatWho = 'you' | 'pip' | 'system' | string

export interface ChatMergeItem { msg_id: string; who: 'you' | 'pip' | 'merge'; text: string }

export interface ChatMsg {
  msg_id: string
  chat_id: string
  who: ChatWho
  /** text | merge (a brought-back card) | system */
  kind: string
  text: string
  pending: boolean
  created_at: number
  /** a suggested side chat (Pip leads), or a brought-back card's record */
  widget: { type: 'suggest'; title: string; next: string } | { type: 'merge'; [k: string]: unknown } | null
  /** the chat this message was brought back to ('' when not) */
  brought: string
  /** in a side chat's base: the side chat that started from this message */
  hop?: string
  merge?: { branch: string; title: string; mode: 'summary' | 'whole' | 'pick'; items: ChatMergeItem[] }
}

export interface ChatMergeRec { merge_id: string; into: string; upto: string; mode: string; items: string[]; card: string }

export interface ChatSideStatus { word: string; messages: number; new: number; brought: boolean; done: boolean }

/** The main chat (no parent) or a side chat. */
export interface ChatThread {
  chat_id: string
  parent: string
  from: string
  title: string
  named: boolean
  hidden: boolean
  created_at: number
  messages: ChatMsg[]
  merges: ChatMergeRec[]
  status?: ChatSideStatus
  /** where its things are brought back to */
  target?: string
  bring_to?: string
  targets?: string[]
  /** the conversation it grew from, as Pip sees it */
  base?: ChatMsg[]
}

export interface ChatView {
  chat_id: string
  title: string
  named: boolean
  project: string
  project_name: string
  lead: 'me' | 'pippin'
  created_at: number
  updated_at: number
  chats: ChatThread[]
  pending: boolean
}

export interface ChatListing {
  chat_id: string
  title: string
  named: boolean
  project: string
  project_name: string
  updated_at: number
  sides: { chat_id: string; title: string; depth: number; done: boolean }[]
}

export interface ChatBrought { merge_id: string; card: string; into: string; into_title: string; followup: string }
