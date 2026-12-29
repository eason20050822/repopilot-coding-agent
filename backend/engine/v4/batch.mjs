/** One JSON batch on stdin. No shell interpolation, file access or network requests. */
import { readFileSync } from 'node:fs'
import { compose } from './protocol.mjs'

const evidence = JSON.parse(readFileSync(0, 'utf8'))
process.stdout.write(JSON.stringify(evidence.map(compose)))
