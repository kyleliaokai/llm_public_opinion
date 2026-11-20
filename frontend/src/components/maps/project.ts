export interface Bounds { lonMin: number; lonMax: number; latMax: number; latMin: number }

/** Equirectangular projection into a w x h box. */
export function project(lon: number, lat: number, w: number, h: number, b: Bounds): [number, number] {
  return [((lon - b.lonMin) / (b.lonMax - b.lonMin)) * w, ((b.latMax - lat) / (b.latMax - b.latMin)) * h]
}

export function mapHeight(w: number, b: Bounds): number {
  return (w * (b.latMax - b.latMin)) / (b.lonMax - b.lonMin)
}

export interface WorldDots { bounds: Bounds; step: number; isos: string[]; dots: [number, number, number][]; centroids: Record<string, [number, number]> }

let worldDots: Promise<WorldDots> | null = null
export function loadWorldDots(): Promise<WorldDots> {
  worldDots ??= fetch('/geo/world-dots.json').then((r) => r.json())
  return worldDots
}

let chinaGeo: Promise<any> | null = null
export function loadChinaGeo(): Promise<any> {
  chinaGeo ??= fetch('/geo/china.json').then((r) => r.json())
  return chinaGeo
}
