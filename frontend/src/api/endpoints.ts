import { apiGet } from './client'
import type { AsOfInfo, CountryOpt, FilterDictionaries, IngestData, IngestDictionaries, PathogenOpt, ProvinceOpt, Range, SymptomData, VolumeKeywordCoverage } from './types'

export const getAsOf = () => apiGet<AsOfInfo>('/api/meta/as-of')
export const getFilterDictionaries = () => apiGet<FilterDictionaries>('/api/meta/dictionaries')
export const getPathogens = (r: Range) => apiGet<PathogenOpt[]>('/api/meta/pathogens', { ...r })
export const getCountries = (r: Range) => apiGet<CountryOpt[]>('/api/meta/countries', { ...r })
export const getProvinces = (r: Range) => apiGet<ProvinceOpt[]>('/api/meta/provinces', { ...r })

import type { ChinaData, Kpi, OpinionPage, Surge, TrendData, VeracitySamplePage, VeracitySummary, VolumeWarningData, WarningRecord, WorldData } from './types'
import type { ResultPublications } from './types'
import type { Params } from './client'

export const getKpis = (p: Params, signal?: AbortSignal) => apiGet<Kpi[]>('/api/overview/kpis', p, signal)
export const getWorld = (p: Params, signal?: AbortSignal) => apiGet<WorldData>('/api/overview/world', p, signal)
export const getChina = (p: Params, signal?: AbortSignal) => apiGet<ChinaData>('/api/overview/china', p, signal)
export const getTrend = (p: Params, signal?: AbortSignal) => apiGet<TrendData>('/api/overview/trend', p, signal)
export const getSurges = (p: Params, signal?: AbortSignal) => apiGet<Surge[]>('/api/overview/surges', p, signal)
export const getOpinions = (p: Params, signal?: AbortSignal) => apiGet<OpinionPage>('/api/opinions', p, signal)
export const getWarnings = (p: Params) => apiGet<WarningRecord[]>('/api/warning', p)
export const getVolumeWarnings = (p: Params, signal?: AbortSignal) => apiGet<VolumeWarningData>('/api/warning/volume', p, signal)
export const getVolumeWarningKeywordCoverage = (p: Params, signal?: AbortSignal) => apiGet<VolumeKeywordCoverage>('/api/warning/volume/keyword-coverage', p, signal)
export const getOverviewWarnings = (p: Params, signal?: AbortSignal) => apiGet<Pick<VolumeWarningData, 'items' | 'query_end'>>('/api/overview/warnings', p, signal)
export const getVeracitySummary = (p: Params, signal?: AbortSignal) => apiGet<VeracitySummary>('/api/veracity/summary', p, signal)
export const getVeracitySamples = (p: Params, signal?: AbortSignal) => apiGet<VeracitySamplePage>('/api/veracity/samples', p, signal)
export const getSymptoms = (p: Params, signal?: AbortSignal) => apiGet<SymptomData>('/api/veracity/symptoms', p, signal)
export const getPublications = (signal: AbortSignal) => apiGet<ResultPublications>('/api/ingest/publications', undefined, signal)
export const getIngestStatus = (p: Params) => apiGet<IngestData>('/api/ingest/status', p)
export const getIngestCoverage = (p: Params, signal?: AbortSignal) => apiGet<import('./types').IngestCoverage>('/api/ingest/coverage', p, signal)
export const getCountryVolume = (p: Params, signal?: AbortSignal) => apiGet<import('./types').CountryVolume>('/api/ingest/country-volume', p, signal)
export const getIngestDictionaries = (p: Params) => apiGet<IngestDictionaries>('/api/ingest/dictionaries', p)
