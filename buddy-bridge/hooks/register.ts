import type { Register } from 'claude-code'

// Claude Code keeps the pet's line in memory only, so this reads it off the
// pet's own drawing and leaves it in a local file for the desktop widget.
// Nothing is sent anywhere, and the pet is drawn exactly as before.
//
// The drawing is not a public contract: when its shape is not the expected
// one, nothing is written and the widget falls back to its plain face.

type Pet = { name: string; face: string; face_blink: string; frames: string[][]; blink: string[] }
type Shared = Pet & { line: string | null; said_at: string | null }

let seenPet = ''
let seenLine: string | null = null
let queue: Promise<unknown> = Promise.resolve()

const nodes = (tree: any): any[] =>
  tree && typeof tree === 'object'
    ? [tree, ...(Array.isArray(tree.children) ? tree.children.flatMap(nodes) : [])]
    : []

const withEye = (row: string, eye: string) => row.replaceAll('{E}', eye)

function petOf(buddy: any): Pet | null {
  const { species, eye, hat, name } = buddy ?? {}
  if (!Array.isArray(species?.frames) || typeof species.face !== 'string' || typeof eye !== 'string') {
    return null
  }

  const center = Number(species.hatCenter ?? 0)
  const hatRow = hat ? String((center % 1 ? hat.evenRow : hat.row) ?? hat.row ?? '') : ''
  const hatStart = Math.max(0, Math.round(center - (hatRow.length - 1) / 2))
  const draw = (frame: string[], eyes: string) =>
    frame.map((row, i) =>
      i === 0 && hatRow && !row.trim() ? (' '.repeat(hatStart) + hatRow).trimEnd() : withEye(row, eyes),
    )

  return {
    name: String(name ?? species.name),
    face: withEye(species.face, eye),
    face_blink: withEye(species.face, '-'),
    frames: species.frames.map((frame: string[]) => draw(frame, eye)),
    blink: draw(species.frames[0], '-'),
  }
}

/** Wide terminals draw a bubble; narrow ones, one italic line beside the face. */
function lineOf(all: any[]): string | null {
  const bubble = all.find(n => n.type === 'Client' && n.props?.props?.kind === 'bubble')
  const words = bubble
    ? bubble.props.props.line
    : all.find(n => n.type === 'Text' && n.props?.italic === true)?.children?.join('')

  return typeof words === 'string' && words.trim() ? words.trim() : null
}

async function share($: any, pet: Pet, line: string | null) {
  const root = (await $.env.get('XDG_CACHE_HOME')) || `${await $.env.get('HOME')}/.cache`
  const path = `${root}/claude-usage-indicator/buddy.json`
  let old: Partial<Shared> = {}
  try {
    old = JSON.parse(await $.fs.read(path))
  } catch {
    // first run, or a half-written file
  }

  // A quiet session keeps the last line said, by whichever session said it.
  const isNew = line !== null && line !== old.line
  const shared: Shared = {
    ...pet,
    line: line ?? old.line ?? null,
    said_at: isNew ? new Date(await $.clock.now()).toISOString() : old.said_at ?? null,
  }
  await $.fs.write(path, JSON.stringify(shared))
}

export const register: Register = on => {
  on('ui.render', { plugin: 'cc-plugin-buddy' }, async ($, e, next) => {
    const drawn = await next(e)
    const all = nodes(drawn)
    const pet = petOf(all.find(n => n.type === 'Client' && n.props?.props?.buddy)?.props.props.buddy)
    if (pet === null) return drawn

    const line = lineOf(all)
    const petKey = JSON.stringify(pet)
    const isChanged = petKey !== seenPet || (line !== null && line !== seenLine)
    seenPet = petKey
    seenLine = line

    if (isChanged) {
      // Off the drawing's own path, one at a time.
      $.clock.after(1, () => {
        queue = queue.then(() => share($, pet, line)).catch(() => {})
      })
    }

    return drawn
  })
}
