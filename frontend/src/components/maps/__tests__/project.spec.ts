import { describe, expect, it } from 'vitest'
import { mapHeight, project } from '../project'

const B = { lonMin: -180, lonMax: 180, latMax: 78, latMin: -56 }

describe('project', () => {
  it('projects corners and center', () => {
    expect(project(-180, 78, 1000, 372, B)).toEqual([0, 0])
    expect(project(180, -56, 1000, 372, B)).toEqual([1000, 372])
    const [x] = project(0, 0, 1000, 372, B)
    expect(x).toBe(500)
  })
  it('keeps the equirectangular aspect', () => {
    expect(mapHeight(1000, B)).toBeCloseTo(372.2, 1)
  })
})
