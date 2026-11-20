import { apiGet } from './client'
import type { AsOfInfo, CountryOpt, PathogenOpt, ProvinceOpt, Range } from './types'

export const getAsOf = () => apiGet<AsOfInfo>('/api/meta/as-of')
export const getPathogens = (r: Range) => apiGet<PathogenOpt[]>('/api/meta/pathogens', { ...r })
export const getCountries = (r: Range) => apiGet<CountryOpt[]>('/api/meta/countries', { ...r })
export const getProvinces = (r: Range) => apiGet<ProvinceOpt[]>('/api/meta/provinces', { ...r })
