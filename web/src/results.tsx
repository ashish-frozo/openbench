import { useEffect, useRef, useState } from 'react'
import { api, text } from './model'
import type { Comparison, Run, RunEvent, RunRow, Sample, Verdict } from './model'
import { Field } from './editor'

export function VerdictBadge({value}: {value: Verdict | null | undefined}) {
  return <span className={`verdict verdict-${value?.toLowerCase() ?? 'pending'}`}>{value ?? 'RUNNING'}</span>
}

export function Exports({run, includeHtml = true}: {run: Run; includeHtml?: boolean}) {
  if (!run.artifacts) return null
  const artifacts = [['report.html', 'HTML'], ['run.json', 'JSON'], ['samples.csv', 'CSV'],
    ['junit.xml', 'JUnit'], ['manifest.json', 'Manifest']]
  if ('report.docx' in run.artifacts) artifacts.push(['report.docx', 'Word'])
  return <div className="exports" aria-label="Export evidence">
    {artifacts.filter(([file]) => includeHtml || file !== 'report.html').map(([file, label]) => <a key={file} href={`/api/runs/${run.id}/artifacts/${file}`} download={file}>{label} ↗</a>)}
  </div>
}

export function SamplePlot({samples, showStepId = true, instrument = false}: {samples: Sample[]; showStepId?: boolean; instrument?: boolean}) {
  const [selected, setSelected] = useState('')
  const [cursor, setCursor] = useState<number | null>(null)
  const groups = Array.from(new Set(samples.map(sample => sample.step_id)))
  const active = groups.includes(selected) ? selected : groups[0]
  const points = samples.filter(sample => sample.step_id === active)
  if (!points.length) return <div className="empty-plot"><span aria-hidden="true">∿</span><p>Measurements appear here during a run.</p></div>
  const values = points.map(point => point.value)
  const minimum = Math.min(...values)
  const maximum = Math.max(...values)
  const divisor = Math.max(Math.abs(minimum), Math.abs(maximum), 1)
  const range = maximum / divisor - minimum / divisor
  const unit = points[0].unit
  const stride = Math.max(1, Math.ceil(values.length / 300))
  const plotted = values.map((value, index) => [value, index] as const)
    .filter(([, index]) => index % stride === 0 || index === values.length - 1)
    .map(([value, index]) => [64 + index * 388 / Math.max(1, values.length - 1),
      range > 0 ? 108 - 88 * (value / divisor - minimum / divisor) / range : 64])
  const position = Math.min(cursor ?? points.length - 1, points.length - 1)
  const reading = points[position]
  const cursorX = 64 + position * 388 / Math.max(1, points.length - 1)
  return <figure className="plot">
    {groups.length > 1 && <Field label="Measurement step"><select value={active} onChange={event => {setSelected(event.target.value); setCursor(null)}}>
      {groups.map(group => <option key={group}>{group}</option>)}
    </select></Field>}
    {instrument && <div className="scope-meter"><span>{cursor === null ? 'Latest reading' : 'Selected reading'}</span>
      <strong>{text(reading.value)} <small>{unit}</small></strong>
      <span>Sample {position + 1} of {points.length} · {text(reading.relative_ms)} ms</span></div>}
    <svg viewBox="0 0 470 146" role="img" aria-label={`${values.length} readings, ${minimum} to ${maximum} ${unit}`}>
      <title>Measurement by sample index</title>
      {[20, 64, 108].map(y => <path key={y} d={`M64 ${y}H452`} className="grid-line" />)}
      <text x="3" y="23">{text(maximum)} {unit}</text>
      <text x="3" y="112">{text(minimum)} {unit}</text>
      <text x="64" y="132">1</text><text x="452" y="132" textAnchor="end">{values.length}</text>
      <text x="258" y="138" textAnchor="middle">Sample index</text>
      {instrument && <line className="scope-cursor" x1={cursorX} x2={cursorX} y1="16" y2="114" />}
      <polyline points={plotted.map(point => point.join(',')).join(' ')} className="trace" />
      {plotted.length < 30 && plotted.map(([x, y]) => <circle key={x} cx={x} cy={y} r="3.5" />)}
    </svg>
    {instrument && points.length > 1 && <div className="scope-controls">
      <label>Inspect sample<input type="range" min={1} max={points.length} value={position + 1}
        onChange={event => setCursor(Number(event.target.value) - 1)} /></label>
      {cursor !== null && <button onClick={() => setCursor(null)}>Follow latest</button>}
    </div>}
    <figcaption>{showStepId && `${active} · `}{values.length} samples · {text(minimum)}–{text(maximum)} {unit}</figcaption>
  </figure>
}

function elapsed(started: string) {
  return Math.max(0, (Date.now() - Date.parse(started)) / 1000)
}

export function RunConsole({run, events, onInspect}: {
  run: Run | null; events: RunEvent[]; onInspect: (id: string) => void
}) {
  const active = run && !run.verdict
  const [seconds, setSeconds] = useState(0)
  const [expanded, setExpanded] = useState(true)
  useEffect(() => {
    if (!active || !run) return
    const start = run.created_at
    const timer = window.setInterval(() => setSeconds(elapsed(start)), 100)
    return () => window.clearInterval(timer)
  }, [active, run])
  const shown = run?.verdict ? run.events : events
  const results = run?.verdict ? run.steps : shown.flatMap(event => event.type === 'step_finished' ? [event.payload] : [])
  const samples = run?.verdict ? run.samples : shown.flatMap(event => event.type === 'sample' ? [event.payload] : [])
  return <section className="console" aria-label="Run console">
    <div className="console-header">
      <button className="subtle" onClick={() => setExpanded(!expanded)} aria-expanded={expanded}>
        <span aria-hidden="true">{expanded ? '⌄' : '›'}</span> Run console
      </button>
      {run && <div className="inline"><span role="status"><VerdictBadge value={run.verdict} /></span>
        <span className="small mono">{(active ? seconds : (run.duration_ms ?? 0) / 1000).toFixed(2)} s</span></div>}
      {run && <Exports run={run} />}
    </div>
    {expanded && <div className="console-body">
      <div className="timeline"><h3>Timeline</h3>
        {!!results.length && <details><summary>Step timing profile</summary>
          <table><thead><tr><th>Step</th><th>Elapsed (ms)</th></tr></thead>
            <tbody>{[...results].sort((a, b) => b.duration_ms - a.duration_ms).map(row =>
              <tr key={row.step_id}><td>{row.step_id}</td><td>{row.duration_ms}</td></tr>)}</tbody>
          </table></details>}
        {!run && <p className="muted">Run a simulation to see step evidence.</p>}
        {run?.message && <p className="field-error">{run.message}</p>}
        {run?.verdict === 'CANCELED' && <p className="small">Partial results · Run stopped by operator</p>}
        {results.map(result => <button className="timeline-item" key={result.step_id}
          onClick={() => onInspect(result.step_id)}>
          <span>{result.step_id}</span><span className="mono">{typeof result.output === 'number' ? `${text(result.output)} ${result.unit ?? ''}` : ''}</span>
          <VerdictBadge value={result.status} />
        </button>)}
      </div>
      <div className="chart"><h3>Measurements</h3><SamplePlot samples={samples} /></div>
    </div>}
  </section>
}

type ComparedStep = Comparison['steps'][number]
type ComparedLimit = {lower: number; upper: number; inclusive: boolean}

function asLimit(value: unknown): ComparedLimit | undefined {
  if (typeof value === 'object' && value !== null && 'lower' in value && typeof value.lower === 'number'
    && 'upper' in value && typeof value.upper === 'number' && 'inclusive' in value && typeof value.inclusive === 'boolean') {
    return {lower: value.lower, upper: value.upper, inclusive: value.inclusive}
  }
}

function checkSummary(row: ComparedStep): string {
  const before = asLimit(row.baseline_limit)
  const after = asLimit(row.candidate_limit)
  const format = (value: number) => [String(value), row.unit].filter(Boolean).join(' ')
  const facts: string[] = []
  if (typeof row.baseline === 'number' && typeof row.candidate === 'number') {
    facts.push(row.baseline === row.candidate
      ? `The checked value stayed at ${format(row.baseline)}.`
      : `The checked value changed from ${format(row.baseline)} to ${format(row.candidate)}.`)
  }
  if (before && after) {
    for (const bound of ['lower', 'upper'] as const) {
      if (before[bound] !== after[bound]) facts.push(
        `The ${bound} limit ${after[bound] > before[bound] ? 'increased' : 'decreased'} from ${format(before[bound])} to ${format(after[bound])}.`)
    }
    if (before.inclusive !== after.inclusive) facts.push(after.inclusive
      ? 'Values on the limits now pass.' : 'Values on the limits now fail.')
  }
  if (row.baseline_status !== row.candidate_status) {
    if (!row.baseline_status) facts.push(`This check appears only in the candidate run (${row.candidate_status}).`)
    else if (!row.candidate_status) facts.push(`This check appears only in the baseline run (${row.baseline_status}).`)
    else facts.push(`The check changed from ${row.baseline_status} to ${row.candidate_status}.`)
  }
  return facts.join(' ')
}

function changedCheck(row: ComparedStep) {
  const a = asLimit(row.baseline_limit), b = asLimit(row.candidate_limit)
  return (a || b) && (row.baseline_status !== row.candidate_status || row.baseline !== row.candidate ||
    a?.lower !== b?.lower || a?.upper !== b?.upper || a?.inclusive !== b?.inclusive)
}

export function History({rows, projectId, onOpen, showError, currentRun}: {
  rows: RunRow[]; projectId: string; onOpen: (id: string) => void
  showError: (error: unknown) => void; currentRun: Run | null
}) {
  const [baseline, setBaseline] = useState('')
  const [candidate, setCandidate] = useState('')
  const [note, setNote] = useState('')
  const [approved, setApproved] = useState<{run_id: string; note: string}>()
  useEffect(() => {
    let stale = false
    void api<{run_id: string; note: string}[]>(`/projects/${projectId}/baseline`).then(items => {
      if (!stale) setApproved(items[0])
    }, showError)
    return () => {stale = true}
  }, [projectId, showError])
  const [result, setResult] = useState<Comparison>()
  const comparisonRequest = useRef(0)
  const completed = rows.filter(row => row.verdict)
  const checks = result?.steps.filter(changedCheck) ?? []
  const requestComparison = (older: string, newer: string) => {
    setBaseline(older)
    setCandidate(newer)
    setResult(undefined)
    const ticket = ++comparisonRequest.current
    void api<Comparison>('/runs/compare', {baseline_id: older, candidate_id: newer}).then(value => {
      if (comparisonRequest.current === ticket) setResult(value)
    }).catch(error => { if (comparisonRequest.current === ticket) showError(error) })
  }
  const comparisonOptions = completed.map(row =>
    <option key={row.id} value={row.id}>{row.verdict} · {new Date(row.created_at).toLocaleString()} · {row.id.slice(0, 6)}</option>)
  return <div className="config-content history">
    <h2>Run history</h2>
    {!rows.length ? <p className="muted">Run this workflow to build its evidence history.</p> : <>
      <div className="table-wrap"><table>
        <thead><tr><th>Started</th><th>Verdict</th><th>Revision</th><th>Mode</th><th>Duration</th><th>Evidence</th></tr></thead>
        <tbody>{rows.map(row => <tr key={row.id}>
          <td>{new Date(row.created_at).toLocaleString()}</td><td><VerdictBadge value={row.verdict} /></td>
          <td className="mono" title={row.workflow_sha256}>{row.workflow_sha256.slice(0, 8)}</td>
          <td>Simulation</td><td className="mono">{row.duration_ms === undefined || row.duration_ms === null ? '—' : `${row.duration_ms} ms`}</td>
          <td><button onClick={() => onOpen(row.id)} aria-label={`Open ${row.verdict ?? 'running'} run from ${new Date(row.created_at).toLocaleString()}`}>Open</button></td>
        </tr>)}</tbody>
      </table></div>
      <hr /><div className="inline comparison-heading"><h2>Compare runs</h2>
        {completed.length >= 2 && <button onClick={() => requestComparison(completed[1].id, completed[0].id)}>Compare last two runs</button>}
      </div><div className="split">
        <Field label="Baseline run"><select value={baseline} onChange={event => {comparisonRequest.current++; setBaseline(event.target.value); setResult(undefined)}}>
          <option value="">Select baseline</option>{comparisonOptions}</select></Field>
        <Field label="Candidate run"><select value={candidate} onChange={event => {comparisonRequest.current++; setCandidate(event.target.value); setResult(undefined)}}>
          <option value="">Select candidate</option>{comparisonOptions}</select></Field>
      </div>
      <button disabled={!baseline || !candidate || baseline === candidate}
        onClick={() => requestComparison(baseline, candidate)}>Compare selected runs</button>
      {result && <div className="comparison">
        <h3>{result.comparable ? 'Comparable runs' : 'Different measurement context'}</h3>
        <p className="inline"><VerdictBadge value={result.baseline_verdict} /> → <VerdictBadge value={result.candidate_verdict} /></p>
        {!result.comparable && <p>The measurement context changed. Review the differences before comparing readings.</p>}
        {result.comparable && (checks.length ? checks.map(row => <p key={row.step_id}>
          <strong>{row.step_id}</strong> · {checkSummary(row)}
        </p>) : <p>{result.baseline_verdict === result.candidate_verdict
          ? 'The run verdict stayed the same. No changes to recorded limit checks were found.'
          : 'The run verdict changed. See step outcomes in Technical details.'}</p>)}
        <details><summary>Technical details</summary>
        {result.changes.map(change => <p className="small" key={change.field}>
          <strong>{change.field}</strong> <span className="mono">{text(change.baseline)} → {text(change.candidate)}</span>
        </p>)}
        <div className="table-wrap"><table><thead><tr><th>Step</th><th>Baseline</th><th>Candidate</th><th>Delta</th><th>Limits</th></tr></thead>
        <tbody>{[...result.steps].sort((a, b) => Number(!!changedCheck(b)) - Number(!!changedCheck(a))).map(row => <tr key={row.step_id}>
          <th>{row.step_id}</th><td>{text(row.baseline)} {row.unit}<br />{row.baseline_status}</td>
          <td>{text(row.candidate)} {row.unit}<br />{row.candidate_status}</td>
          <td>{text(row.absolute_delta)}{row.relative_delta !== null &&
            ` (${text(row.relative_delta * 100)}%)`}</td>
          <td>{text(row.baseline_limit)} → {text(row.candidate_limit)}</td>
        </tr>)}</tbody></table></div></details>
      </div>}
      <details><summary>Approve a project baseline</summary>
        <Field label="Approval note"><input value={note} onChange={event => setNote(event.target.value)} placeholder="Reason for choosing this run" /></Field>
        <button disabled={!baseline || !note.trim()} onClick={() => {
          if (!window.confirm('Approve the selected run as this workflow baseline?')) return
          void api(`/projects/${projectId}/baseline`, {run_id: baseline, note, approved: true})
            .then(() => setApproved({run_id: baseline, note})).catch(showError)
        }}>Approve selected baseline</button>
        {approved && <p role="status">Baseline approved · {approved.run_id}<br />{approved.note}</p>}
      </details>
    </>}
    {currentRun?.verdict && <p className="small mono">Selected run · {currentRun.id}</p>}
  </div>
}
