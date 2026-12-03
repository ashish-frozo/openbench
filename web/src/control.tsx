import { useState } from 'react'
import { insertBlock } from './blocks'
import { catalog } from './model'
import type { Workflow } from './model'

export function RepeatGroup({workflow, update}: {workflow: Workflow; update: (next: Workflow) => void}) {
  const [startId, setStart] = useState('')
  const [endId, setEnd] = useState('')
  const [count, setCount] = useState(2)
  const [notice, setNotice] = useState('')
  const start = Math.max(0, workflow.steps.findIndex(step => step.id === startId))
  const end = Math.max(start, workflow.steps.findIndex(step => step.id === endId))
  const size = end - start + 1
  const maximum = 1 + Math.floor((100 - workflow.steps.length) / size)
  const valid = Number.isInteger(count) && count >= 2 && count <= maximum
  if (!workflow.steps.length) return null

  function repeat() {
    const steps = workflow.steps.slice(start, end + 1)
    const block = {steps, resources: {}, parameters: {}}
    let next = workflow
    for (let pass = 1; pass < count; pass++) {
      next = insertBlock(next, block, end + 1 + (pass - 1) * size)
    }
    update(next)
    setNotice(`Inserted ${size * (count - 1)} blocks after ${workflow.steps[end].id}.`)
  }

  return <details><summary>Repeat a group</summary>
    <p className="small muted">Repeat consecutive blocks as editable copies. Each pass uses the same resources and settings.</p>
    <label className="field">From block<select value={workflow.steps[start].id} onChange={event => setStart(event.target.value)}>
      {workflow.steps.map((step, index) => <option key={index} value={step.id}>{index + 1}. {step.label || catalog[step.type].label}</option>)}
    </select></label>
    <label className="field">Through block<select value={workflow.steps[end].id} onChange={event => setEnd(event.target.value)}>
      {workflow.steps.slice(start).map((step, index) => <option key={index} value={step.id}>{start + index + 1}. {step.label || catalog[step.type].label}</option>)}
    </select></label>
    <label className="field">Total passes<input type="number" min={2} max={maximum} value={Number.isNaN(count) ? '' : count}
      onChange={event => setCount(event.target.valueAsNumber)} /></label>
    {!valid && <p className="field-error">{maximum < 2 ? 'This group would exceed 100 blocks.' : `Choose 2 to ${maximum} passes.`}</p>}
    <button disabled={!valid} onClick={repeat}>Insert repeated blocks</button>
    {notice && <p className="small" role="status">{notice}</p>}
  </details>
}
