import { useRef, useState } from 'react'
import { api } from './model'
import type { Workflow } from './model'

type Change = {label: string; before: unknown; after: unknown; apply: (next: Workflow) => void}

function comparable(value: unknown): string | undefined {
  return JSON.stringify(value, (_, entry) => entry && typeof entry === 'object' && !Array.isArray(entry)
    ? Object.fromEntries(Object.keys(entry).sort().map(key => [key, entry[key]])) : entry)
}

export function workflowChanges(current: Workflow, incoming: Workflow): Change[] {
  const changes: Change[] = []
  function add(label: string, before: unknown, after: unknown, apply: Change['apply']) {
    if (comparable(before) !== comparable(after)) changes.push({label, before, after, apply})
  }
  for (const key of ['name', 'description', 'parameters', 'resources', 'metadata'] as const) {
    add(key, current[key], incoming[key], next => {
      if (incoming[key] === undefined) delete next[key]
      else Object.assign(next, {[key]: incoming[key]})
    })
  }
  const prior = new Map(current.steps.map(step => [step.id, step]))
  add('Step sequence', current.steps.map(step => step.id), incoming.steps.map(step => step.id), next => {
    next.steps = incoming.steps.map(step => prior.get(step.id) ?? step)
  })
  for (const step of incoming.steps) {
    const old = prior.get(step.id)
    if (old) add(`Step ${step.id}`, old, step, next => {
      next.steps = next.steps.map(item => item.id === step.id ? step : item)
    })
  }
  return changes
}

export function WorkflowChanges({workflow, saved, update}: {workflow: Workflow; saved: Workflow; update: (value: Workflow) => void}) {
  const [selected, setSelected] = useState<string[]>([])
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const latest = useRef(workflow)
  latest.current = workflow
  const changes = workflowChanges(workflow, saved)
  async function merge() {
    const next = structuredClone(workflow)
    for (const change of changes) if (selected.includes(change.label)) change.apply(next)
    setBusy(true)
    try {
      await api('/workflows/validate', {workflow: next})
      if (latest.current !== workflow) throw new Error('The draft changed. Review the changes again.')
      update(next)
      setSelected([])
      setNotice('Selected saved values applied to draft.')
    } catch (error) { setNotice(String(error)) }
    finally { setBusy(false) }
  }
  return <details><summary>Compare draft with saved workflow</summary>
    {changes.length === 0 && <p>No differences.</p>}
    {changes.map(change => <details key={change.label}><summary>{change.label}</summary>
      <label><input type="checkbox" checked={selected.includes(change.label)} onChange={e => setSelected(e.target.checked
        ? [...selected, change.label] : selected.filter(key => key !== change.label))} /> Use saved {change.label}</label>
      <div>Draft<pre>{JSON.stringify(change.before, null, 2) ?? 'Absent'}</pre></div>
      <div>Saved<pre>{JSON.stringify(change.after, null, 2) ?? 'Absent'}</pre></div>
    </details>)}
    {!!changes.length && <button disabled={busy || !changes.some(change => selected.includes(change.label))} onClick={() => void merge()}>Apply selected saved values</button>}
    {notice && <p role="status">{notice}</p>}
  </details>
}
