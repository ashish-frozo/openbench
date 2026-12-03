import { useRef, useState } from 'react'
import { Field } from './editor'
import { api, catalog, stepSummary, text } from './model'
import type { Draft, Run, Workflow } from './model'

const suggestion = 'Measure simulated voltage five times, average it and check 3.2–3.4 V'
const detail = (step: Workflow['steps'][number]) =>
  `${step.label || catalog[step.type].label} · ${stepSummary(step)}`

export function Copilot({workflow, run, apply}: {workflow: Workflow; run: Run | null; apply: (workflow: Workflow) => void}) {
  const [provider, setProvider] = useState<'offline' | 'configured' | 'local'>('offline')
  const [prompt, setPrompt] = useState('')
  const [draft, setDraft] = useState<Draft>()
  const [explanation, setExplanation] = useState('')
  const [message, setMessage] = useState('')
  const [working, setWorking] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [suggestions, setSuggestions] = useState<{id: string; name: string}[]>([])
  const [drafts, setDrafts] = useState<Draft[]>([])
  const pending = useRef(0)
  const proposed = draft?.workflow
  const before = new Map(workflow.steps.map(step => [step.id, step]))
  const after = new Map(proposed?.steps.map(step => [step.id, step]) ?? [])
  const all = [...new Set([...after.keys(), ...before.keys()])]
  const differences = all.filter(id => JSON.stringify(before.get(id)) !== JSON.stringify(after.get(id)))
  const showDraft = (next: Draft) => {
    setDraft(next)
    setSelected(new Set())
  }
  const interact = async (kind: 'draft' | 'explain' | 'templates') => {
    const request = ++pending.current
    setMessage('')
    setWorking(true)
    try {
      if (kind === 'draft') {
        const next = await api<Draft>('/ai/draft', {prompt, provider})
        if (pending.current !== request) return
        showDraft(next)
        setDrafts(current => [...current.slice(-4), next])
      } else if (kind === 'templates') {
        const result = await api<{templates: {id: string; name: string}[]}>('/ai/templates', {prompt})
        if (pending.current !== request) return
        setSuggestions(result.templates)
        if (!result.templates.length) setMessage('Describe a voltage, resistance, or temperature measurement.')
      } else {
        const result = await api<{explanation: string; provider: string}>('/ai/explain', {run_id: run?.id, provider})
        if (pending.current === request) setExplanation(`${result.provider} · ${result.explanation}`)
      }
    } catch (error) {
      if (pending.current === request) setMessage(String(error instanceof Error ? error.message : error))
    } finally {
      if (pending.current === request) setWorking(false)
    }
  }
  const accept = async (next: Workflow) => {
    try {
      await api('/workflows/validate', {workflow: next})
      apply(next)
      setDraft(undefined)
      setMessage('Draft applied. Review the editor before running.')
    } catch (error) {
      setMessage(error instanceof Error ? error.message : String(error))
    }
  }
  return <div className="copilot">
    <h2>Copilot</h2>
    <Field label="Privacy mode"><select value={provider} onChange={event => setProvider(event.target.value as typeof provider)}>
      <option value="offline">Offline composer</option><option value="local">Local model</option><option value="configured">Configured inference provider</option>
    </select></Field>
    <p className="small muted">{provider === 'offline' ? 'Rules and templates run locally.' : provider === 'local' ?
      'The model receives your prompt or selected evidence over loopback.' :
      'The configured endpoint receives your prompt or bounded evidence from the selected run.'}</p>
    <Field label="Describe a simulated workflow"><textarea value={prompt} placeholder={suggestion}
      onChange={event => setPrompt(event.target.value)} /></Field>
    <button className="text-action" onClick={() => setPrompt(suggestion)}>Use voltage example</button>
    <div className="inline">
      <button className="primary" disabled={!prompt.trim() || working} onClick={() => void interact('draft')}>Preview draft</button>
      <button disabled={!prompt.trim() || working} onClick={() => void interact('templates')}>Find template</button>
      {working && <button onClick={() => {
        pending.current++
        setWorking(false)
        void api('/ai/cancel', {}).catch(() => setMessage('The service did not confirm cancellation.'))
      }}>Cancel</button>}
    </div>
    {!!suggestions.length && <div className="notice"><strong>Suggested templates</strong>
      <ul>{suggestions.map(item => <li key={item.id}>{item.name}</li>)}</ul>
      <p>Open a suggested template from the Templates view.</p></div>}
    {working && <p role="status">Preparing response…</p>}
    {message && <p className="notice" role="status">{message}</p>}
    {proposed && <section className="draft">
      <h3>Review draft</h3><p className="small">{draft.provider}</p>
      <div className="split small"><strong>Current</strong><strong>Proposed</strong></div>
      {all.map(id => <div className="diff" key={id}>
        <div className="split"><span>{before.has(id) ? detail(before.get(id)!) : '—'}</span>
          <span>{after.has(id) ? detail(after.get(id)!) : '—'}</span></div>
        {differences.includes(id) && <label className="check"><input type="checkbox" checked={selected.has(id)}
          onChange={event => setSelected(current => {
            const next = new Set(current)
            if (event.target.checked) next.add(id)
            else next.delete(id)
            return next
          })} />{!before.has(id) ? 'Add' : !after.has(id) ? 'Remove' : 'Change'} {id}</label>}
      </div>)}
      {JSON.stringify(workflow.parameters) !== JSON.stringify(proposed.parameters) && <details>
        <summary>Parameter changes</summary>
        <p className="small mono">{text(workflow.parameters)} → {text(proposed.parameters)}</p>
      </details>}
      {JSON.stringify(workflow.resources) !== JSON.stringify(proposed.resources) && <details>
        <summary>Resource changes</summary><p className="small mono">{text(workflow.resources)} → {text(proposed.resources)}</p>
      </details>}
      {draft.warnings.map(warning => <p className="small" key={warning}>{warning}</p>)}
      <div className="inline">
        <button className="primary" onClick={() => void accept(proposed)}>Apply draft</button>
        <button disabled={!selected.size} onClick={() => {
          const retained = workflow.steps.flatMap(step =>
            selected.has(step.id) ? after.has(step.id) ? [after.get(step.id)!] : [] : [step])
          const added = proposed.steps.filter(step => selected.has(step.id) && !before.has(step.id))
          added.forEach(step => {
            const proposedIndex = proposed.steps.indexOf(step)
            const next = proposed.steps.slice(proposedIndex + 1).find(item => retained.some(old => old.id === item.id))
            retained.splice(next ? retained.findIndex(item => item.id === next.id) : retained.length, 0, step)
          })
          void accept({...workflow, steps: retained})
        }}>Apply selected</button>
        <button className="subtle" onClick={() => setDraft(undefined)}>Discard</button>
      </div>
    </section>}
    {!!drafts.length && <details><summary>Recent drafts</summary>
      {drafts.map((item, index) => <button key={index} onClick={() => showDraft(item)}>{item.workflow.name}</button>)}
    </details>}
    <hr /><button disabled={!run?.verdict || working} onClick={() => void interact('explain')}>Explain selected run</button>
    {!run?.verdict && <p className="small muted">Finish or select a run to see an explanation.</p>}
    {explanation && <p className="notice">{explanation}</p>}
  </div>
}
