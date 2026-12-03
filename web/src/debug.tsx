import { useState } from 'react'
import { api, catalog, text } from './model'
import type { Run, RunEvent } from './model'

export function DebugPause({run, events, onError}: {
  run: Run; events: RunEvent[]; onError: (error: unknown) => void
}) {
  const [advancing, setAdvancing] = useState<number>()
  const activity = events.findLast(event => event.type === 'debug_paused' || event.type === 'step_started')
  if (activity?.type !== 'debug_paused') return null
  const {step_id, ticket} = activity.payload
  const step = run.workflow.steps.find(item => item.id === step_id)
  const ref = step && ('input' in step.args ? step.args.input.ref : 'source' in step.args ? step.args.source.ref : '')
  const source = ref?.split('.')[0]
  const values = source ? events.flatMap(event => event.type === 'sample' && event.payload.step_id === source ? [event.payload] : []) : []
  const producer = events.findLast(event => event.type === 'step_finished' && event.payload.step_id === source)
  const result = producer?.type === 'step_finished' ? producer.payload : null
  const inputValue = values.length ? values.slice(0, 8).map(sample => text(sample.value)).join(', ') +
    (values.length > 8 ? ` … (${values.length} samples)` : '') : text(result?.output)
  return <section aria-label="Block debugger" className="configuration">
    <strong role="status">Paused before {step?.label || (step && catalog[step.type].label) || step_id} · {step_id}</strong>
    {ref && <p>Input from {ref} · {inputValue} {result?.unit}</p>}
    <button disabled={advancing === ticket} onClick={async () => {
      setAdvancing(ticket)
      try { await api(`/runs/${run.id}/advance`, {ticket}) }
      catch (error) {setAdvancing(undefined); onError(error)}
    }}>Run next block</button>
    <small> The two-minute simulator limit includes time paused.</small>
  </section>
}
