/** Produce a single interview demo that works on file:// without a server. */
import assert from 'node:assert/strict'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { build } from 'vite'

const { output } = await build({
  mode:'portable',
  build:{
    write:false, copyPublicDir:false, cssCodeSplit:false, modulePreload:false,
    assetsInlineLimit:Number.MAX_SAFE_INTEGER, license:{ fileName:'licenses.md' },
    rolldownOptions:{ output:{ codeSplitting:false } },
  },
})
function asset(suffix) {
  const matches = output.filter(file => file.fileName.endsWith(suffix))
  assert.equal(matches.length,1,'Expected one ' + suffix + ' in ' + output.map(f=>f.fileName))
  return matches[0].code ?? Buffer.from(matches[0].source).toString('utf8')
}

const logo = 'data:image/svg+xml;base64,' + (await readFile('public/mark.svg')).toString('base64')
const css = asset('.css')
const script = asset('.js').replaceAll('./mark.svg', logo)
assert(!/<\/script/i.test(script) && !/<\/style/i.test(css))
assert(!/url\(\s*['"]?(?:[./]|https?:)/.test(css),'External stylesheet dependency')

// Package only known public files. Escaping "<" prevents a logged source
// snippet or ticket from closing the inert JSON script tag.
const getData = async name => JSON.parse(await readFile('public/data/' + (name === 'tools' ? '' : 'v3/') + name + '.json','utf8'))
const cases = await getData('cases')
const names = ['cases','results','localization','diagnostics','tools']
for (const { id } of cases) {
  assert(/^\d{3}$/.test(id))
  for (const version of ['v1','v2','v3']) names.push('runs-' + version + '/' + id)
}
const inert = (id,value) =>
  '<script type="application/json" id="rp-data-' + id + '">' +
  JSON.stringify(value).replaceAll('<','\\u003c') + '</script>'
const records = await Promise.all(names.map(async name => inert(name,await getData(name))))
records.push(inert('licenses', asset('licenses.md')))

const html = asset('index.html')
  .replaceAll('./mark.svg', logo)
  .replace(/<link [^>]*rel="stylesheet"[^>]*>/, () => '<style>' + css + '</style>')
  .replace(/<script [^>]*src="[^"]+"[^>]*><\/script>/, '')
  .replace('</body>', () => records.join('\n') + '\n<script type="module">' + script + '</script>\n</body>')
assert(html.includes('<style>') && !/<script [^>]*src="/.test(html),'Unexpected Vite HTML structure')
await mkdir('standalone',{recursive:true})
await writeFile('standalone/RepoPilot.html', html)
console.log('standalone/RepoPilot.html', names.length, 'records,', Buffer.byteLength(html), 'bytes')
