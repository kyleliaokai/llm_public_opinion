import { defineStore } from 'pinia'
import { getAsOf, getCountries, getPathogens, getProvinces } from '@/api/endpoints'
import type { AsOfInfo, CountryOpt, PathogenOpt, ProvinceOpt, Range } from '@/api/types'

export const useMetaStore = defineStore('meta', {
  state: () => ({
    info: null as AsOfInfo | null,
    pathogens: [] as PathogenOpt[],
    countries: [] as CountryOpt[],
    provinces: [] as ProvinceOpt[],
    error: null as string | null,
  }),
  getters: {
    asOf: (s) => s.info?.as_of ?? null,
  },
  actions: {
    async loadAsOf(): Promise<string> {
      this.info = (await getAsOf()).data
      return this.info.as_of
    },
    async loadOptions(range: Range) {
      try {
        const [p, c, pr] = await Promise.all([getPathogens(range), getCountries(range), getProvinces(range)])
        this.pathogens = p.data
        this.countries = c.data
        this.provinces = pr.data
        this.error = null
      } catch (e) {
        this.error = e instanceof Error ? e.message : String(e)
      }
    },
    pathogenByCode(code: string) { return this.pathogens.find((p) => p.code === code) },
    countryByIso(iso: string) { return this.countries.find((c) => c.iso3 === iso) },
    provinceByCode(code: string) { return this.provinces.find((p) => p.code === code) },
  },
})
