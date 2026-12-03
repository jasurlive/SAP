// locale registry. To add a language:
//   1. copy en.ts to xx.ts and translate it (TypeScript flags missing keys: type it as Messages)
//   2. add a flag component in shared/Flags.tsx
//   3. add an entry below; the language switch in Settings appears once there are two
import type { ComponentType } from 'react'
import en, { type Messages } from './en'
import ru from './ru'
import uz from './uz'
import { FlagGB, FlagRU, FlagUZ } from '../shared/Flags'

export type { MessageKey, Messages } from './en'

type LocaleInfo = {
  name: string // shown in its own language
  flag: ComponentType
  messages: Messages
}

export const LOCALES = {
  en: { name: 'English', flag: FlagGB, messages: en },
  uz: { name: 'O‘zbekcha', flag: FlagUZ, messages: uz },
  ru: { name: 'Русский', flag: FlagRU, messages: ru },
} satisfies Record<string, LocaleInfo>

export type Locale = keyof typeof LOCALES

export const LOCALE_CODES = Object.keys(LOCALES) as Locale[]
export const DEFAULT_LOCALE: Locale = 'en'

export const isLocale = (value: unknown): value is Locale => typeof value === 'string' && value in LOCALES
