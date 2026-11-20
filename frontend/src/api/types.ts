export type Source = 'real' | 'mock' | 'mixed'
export interface Meta { source: Source; as_of: string; note: string | null }
export interface Envelope<T> { data: T; meta: Meta }
