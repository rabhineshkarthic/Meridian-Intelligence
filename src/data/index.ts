import { evMarket } from './projects/ev-market'
import { batterySupply } from './projects/battery-supply'
import { charging } from './projects/charging'
import type { Project } from './types'

export const projects: Project[] = [evMarket, batterySupply, charging]

export const SYNTHETIC_NOTICE =
  'All companies, sources, figures and AI outputs shown are synthetic demonstration data and are not real-world evidence.'

export * from './types'
