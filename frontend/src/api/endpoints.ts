import { apiGet } from './client'
import type { AsOfInfo, CountryOpt, IngestData, IngestDictionaries, PathogenOpt, ProvinceOpt, Range, SymptomData } from './types'

export const getAsOf = () => apiGet<AsOfInfo>('/api/meta/as-of')
export const getPathogens = (r: Range) => apiGet<PathogenOpt[]>('/api/meta/pathogens', { ...r })
export const getCountries = (r: Range) => apiGet<CountryOpt[]>('/api/meta/countries', { ...r })
export const getProvinces = (r: Range) => apiGet<ProvinceOpt[]>('/api/meta/provinces', { ...r })

import type { ChinaData, Kpi, OpinionPage, Surge, TrendData, VeracitySamplePage, VeracitySummary, WarningRecord, WorldData } from './types'
import type { ResultPublications } from './types'
import type { Params } from './client'

export const getKpis = (p: Params) => apiGet<Kpi[]>('/api/overview/kpis', p)
export const getWorld = (p: Params) => apiGet<WorldData>('/api/overview/world', p)
export const getChina = (p: Params) => apiGet<ChinaData>('/api/overview/china', p)
export const getTrend = (p: Params) => apiGet<TrendData>('/api/overview/trend', p)
export const getSurges = (p: Params) => apiGet<Surge[]>('/api/overview/surges', p)
export const getOpinions = (p: Params) => apiGet<OpinionPage>('/api/opinions', p)
export const getWarnings = (p: Params) => apiGet<WarningRecord[]>('/api/warning', p)
export const getVeracitySummary = (p: Params) => apiGet<VeracitySummary>('/api/veracity/summary', p)
export const getVeracitySamples = (p: Params) => apiGet<VeracitySamplePage>('/api/veracity/samples', p)
export const getSymptoms = (p: Params) => apiGet<SymptomData>('/api/veracity/symptoms', p)
export const getPublications = (signal: AbortSignal) => apiGet<ResultPublications>('/api/ingest/publications', undefined, signal)
export const getIngestStatus = (p: Params) => apiGet<IngestData>('/api/ingest/status', p)
export const getIngestDictionaries = (p: Params) => apiGet<IngestDictionaries>('/api/ingest/dictionaries', p)
