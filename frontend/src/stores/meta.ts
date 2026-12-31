import { defineStore } from 'pinia'
import { getAsOf, getCountries, getFilterDictionaries, getPathogens, getProvinces } from '@/api/endpoints'
import type { AsOfInfo, CountryOpt, PathogenOpt, ProvinceOpt, Range, VolumeKeyword } from '@/api/types'

let optionsSeq = 0

export const useMetaStore = defineStore('meta', {
  state: () => ({
    info: null as AsOfInfo | null,
    pathogens: [] as PathogenOpt[],
    volumeKeywords: [] as VolumeKeyword[],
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
    async loadDictionaries() {
      const result = await getFilterDictionaries()
      this.pathogens = result.data.pathogens
      this.volumeKeywords = result.data.keyword_dictionary ?? []
      this.countries = result.data.countries
      this.provinces = result.data.provinces
      this.error = null
    },
    async loadOptions(range: Range) {
      const id = ++optionsSeq
      try {
        const [p, c, pr] = await Promise.all([getPathogens(range), getCountries(range), getProvinces(range)])
        if (id !== optionsSeq) return
        this.pathogens = p.data
        this.countries = c.data
        this.provinces = pr.data
        this.error = null
      } catch (e) {
        if (id !== optionsSeq) return
        this.error = e instanceof Error ? e.message : String(e)
      }
    },
    known() {
      return {
        pathogens: new Set(this.pathogens.map((p) => p.code)),
        countries: new Set(this.countries.map((c) => c.iso3)),
        provinces: new Set(this.provinces.map((p) => p.code)),
      }
    },
    pathogenByCode(code: string) { return this.pathogens.find((p) => p.code === code) },
    countryByIso(iso: string) { return this.countries.find((c) => c.iso3 === iso) },
    provinceByCode(code: string) { return this.provinces.find((p) => p.code === code) },
  },
})
