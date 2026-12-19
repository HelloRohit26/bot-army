// The seven scenes of the landing page. Each has its own signal-flag colour, dot figure and copy.
export const FLAG = { black: '#111110', blue: '#1c3fe0', red: '#d9291c', yellow: '#ffcd1f', white: '#f4f4f0' } as const

export type SceneId = 'squad' | 'browser' | 'server' | 'chat' | 'route' | 'report' | 'army'

export interface Scene {
  id: SceneId
  tab: string
  word: string
  room: string
  ink: string
  accent: string
  /** labels floating around the figure: text and position on the stage */
  tags: [string, number, number, number][]
}

export const SCENES: Scene[] = [
  { id: 'squad', tab: 'Intro', word: 'BOT ARMY', room: FLAG.black, ink: FLAG.white, accent: FLAG.yellow, tags: [] },
  { id: 'browser', tab: 'Explore', word: 'EXPLORE', room: FLAG.blue, ink: FLAG.white, accent: FLAG.yellow,
    tags: [['Slow 3G', -2.35, 2.6, .9], ['Low vision', -.9, 3.45, 0], ['Types in Hinglish', .75, 3.75, -.3], ['Keyboard only', 2.2, 3.4, 0]] },
  { id: 'server', tab: 'Load', word: 'LOAD', room: FLAG.red, ink: FLAG.white, accent: FLAG.yellow,
    tags: [['Ramp', -2.2, 2.75, 0], ['Spike', -.95, 3.95, 0], ['Soak', .95, 3.95, 0], ['Stress', 2.2, 2.75, 0]] },
  { id: 'chat', tab: 'Chat test', word: 'JUDGE', room: FLAG.yellow, ink: FLAG.black, accent: FLAG.red,
    tags: [['Correct?', -1.9, 3.5, 0], ['Helpful?', -.3, 3.6, 0], ['Made up?', 1.5, 3.75, 0]] },
  { id: 'route', tab: 'Hybrid', word: 'HYBRID', room: FLAG.white, ink: FLAG.black, accent: FLAG.red,
    tags: [['Find the route', -2.2, 2.95, 0], ['Send the crowd', 2.3, 3.2, 0]] },
  { id: 'report', tab: 'Report', word: 'REPORT', room: FLAG.black, ink: FLAG.white, accent: FLAG.yellow,
    tags: [['Fix first', -2.2, 2.75, .3], ['Breaking point', 2.0, 3.15, -.2]] },
  { id: 'army', tab: 'Launch', word: 'LAUNCH', room: FLAG.blue, ink: FLAG.white, accent: FLAG.yellow, tags: [] },
]

/** Dots that act as users on the Load scene. */
export const SWARM = 20_000
export const DOTS = 50_000
