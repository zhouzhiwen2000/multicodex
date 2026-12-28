import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import test from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import Markdown from 'react-markdown'
import gfm from 'remark-gfm'
import math from 'remark-math'
import katex from 'rehype-katex'
import { normalizeLatex } from '../src/latex.ts'

function render(text) {
  const html = renderToStaticMarkup(
    createElement(Markdown, {
      remarkPlugins: [gfm, math],
      rehypePlugins: [[katex, { strict: false, trust: false }]],
      children: normalizeLatex(text),
    }),
  )
  assert.doesNotMatch(html, /katex-error/)
  return html
}

test('boxed formulas use the same KaTeX build for layout and styling', () => {
  const require = createRequire(import.meta.url)
  const renderer = createRequire(require.resolve('rehype-katex'))
  assert.equal(renderer.resolve('katex'), require.resolve('katex'))
  const html = render(String.raw`\[\boxed{G_d(f)=A_d(f)e^{j\theta_d(f)}}\]`)
  assert.match(html, /fbox/)
})

test('Codex inline delimiters work next to Chinese text, other formulas and dollar math', () => {
  const html = render(String.raw`速度 \(v=\frac{x}{t}\)，\(\alpha\)\(\beta\) 和 $y_1$。`)
  assert.equal(html.match(/class="katex"/g).length, 4)
  assert.match(html, /<mfrac>/)
  assert.doesNotMatch(html, /katex-display/)
})

test('preserve aligned rows, spacing and standalone operators in display math', () => {
  const html = render(String.raw`推导
\[
\begin{aligned}
a &= b^2 \\[4pt]
c &= \sqrt{d}
\end{aligned}
\]
\[
x
=
y + 1
\]
结果`)
  assert.equal(html.match(/class="katex-display"/g).length, 2)
  assert.match(html, /<mtable/)
  assert.doesNotMatch(html, /<h1>/)
})

test('single-line, multi-line and fenced displays use display mode', () => {
  for (const text of ['\\[x^2\\]', '$$x^2$$', '$$\n x^2 \n$$', '```math\nx^2\n```']) {
    assert.match(render(text), /class="katex-display"/)
  }
})

test('leave code, escaped delimiters and unfinished streaming text alone', () => {
  for (const text of [
    '`\\(x\\)`',
    '```latex\n\\[a+b\\]\n```',
    '~~~python\nprint("\\\\(x\\\\)")\n~~~',
    '```text\n\\(incomplete fence\\)',
    String.raw`\\(example\\)`,
    '\\[\n\\frac{a}',
  ]) {
    assert.equal(normalizeLatex(text), text)
    assert.doesNotMatch(render(text), /class="katex"/)
  }
  const full = '\\[\n\\frac{a}{b}\n\\]'
  for (let i = 0; i < full.length; i++) assert.equal(normalizeLatex(full.slice(0, i)), full.slice(0, i))
  assert.match(render(full), /<mfrac>/)
})
