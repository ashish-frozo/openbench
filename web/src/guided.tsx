import { useState } from 'react'
import { CsvPicker } from './data'
import { OperatorPanel } from './operator-panel'
import { Field } from './editor'
import { catalog, operations, quantities, text } from './model'
import type { Limit, Run, RunEvent, Step, Workflow } from './model'
import { Exports, SamplePlot, VerdictBadge } from './results'

type Assertion = Extract<Step, {type: 'assert_range'}>

function bound(workflow: Workflow, limit: Limit) {
  if ('value' in limit) return limit
  const parameter = workflow.parameters?.[limit.param]
  return parameter && {value: parameter.default, unit: parameter.unit}
}

export function GuidedRun({projectId, workflow, run, events, update, edit}: {
  projectId: string; workflow: Workflow; run: Run | null; events: RunEvent[]
  update: (workflow: Workflow) => void; edit: () => void
}) {
  const [changeCsv, setChangeCsv] = useState(false)
  const enabled = workflow.steps.filter(step => step.enabled !== false)
  const inputs = enabled.filter(step => step.type === 'measure' || step.type === 'import_csv')
  const assertions = enabled.filter(step => step.type === 'assert_range')
  const check = assertions.length === 1 ? assertions[0] : undefined
  const lower = check && bound(workflow, check.args.lower)
  const upper = check && bound(workflow, check.args.upper)
  const editable = check && lower && upper && lower.unit === upper.unit &&
    !('param' in check.args.lower && 'param' in check.args.upper && check.args.lower.param === check.args.upper.param)
  const samples = run?.verdict ? run.samples : events.flatMap(event => event.type === 'sample' ? [event.payload] : [])
  const recordedInputs = run?.workflow.steps.filter(step => step.enabled !== false && (step.type === 'measure' || step.type === 'import_csv')) ?? []
  const recordedCsv = recordedInputs.filter(step => step.type === 'import_csv')
  const storedChecks = run?.steps.filter(step => step.status === 'FAIL' || (step.limit && step.status === 'PASS')) ?? []
  const stored = storedChecks.find(step => step.status === 'FAIL') ?? (storedChecks.length === 1 ? storedChecks[0] : undefined)
  const checkedStep = run?.workflow.steps.find(step => step.id === stored?.step_id)
  const sourceId = checkedStep?.type === 'assert_range' ? checkedStep.args.input.ref.split('.')[0] : undefined
  const source = run?.workflow.steps.find(step => step.id === sourceId)
  const statistic = source?.type === 'aggregate' ? operations[source.args.operation] : 'Observed value'
  const input = inputs.length === 1 ? inputs[0] : undefined
  const sampleLabel = input?.type === 'measure' ? `${input.args.until ? 'Up to ' : ''}${input.args.count} readings · ${quantities[input.args.quantity]}`
    : input?.type === 'import_csv' ? `${input.args.column} · ${input.args.unit}`
      : inputs.length ? `${inputs.length} data sources` : 'No measurement sources'
  const settingsChanged = stored?.step_id === check?.id && stored?.limit && lower && upper &&
    (stored.limit.lower !== lower.value || stored.limit.upper !== upper.value)

  function setLimit(key: 'lower' | 'upper', value: number) {
    if (!check) return
    const limit = check.args[key]
    if ('param' in limit) {
      const parameters = workflow.parameters ?? {}
      update({...workflow, parameters: {...parameters, [limit.param]: {...parameters[limit.param], default: value}}})
    } else {
      const next: Assertion = {...check, args: {...check.args, [key]: {...limit, value}}}
      update({...workflow, steps: workflow.steps.map(step => step.id === check.id ? next : step)})
    }
  }

  return <div className="guided-grid">
    <section className="reading-panel" aria-label="Run console">
      <div className="console-header reading-header">
        <div><h2>{run ? 'Run result' : 'Readings'}</h2>
          {recordedCsv.map(step => <p className="muted small" key={step.id}>
            CSV replay · {step.args.source_name || step.args.file} · {step.args.column} · {samples.filter(s => s.step_id === step.id).length} readings
          </p>)}
          {run && (recordedCsv.length === 0 || recordedCsv.length !== recordedInputs.length) && <p className="muted small">{samples.length} {samples.length === 1 ? 'reading' : 'readings'} collected</p>}</div>
        {run && <div role="status" className="reading-verdict">{run.verdict === 'FAIL' && <strong>Outside limits</strong>}
          <VerdictBadge value={run.verdict} /></div>}
      </div>
      {stored && typeof stored.output === 'number' && <div className="reading-summary">
        <div><p className="reading-label">{statistic}</p><strong className="reading-value">{text(stored.output)} <small>{stored.unit}</small></strong></div>
        {stored.limit && <div><p className="reading-label">Limits used in this run</p>
          <strong className="reading-limits">{text(stored.limit.lower)} to {text(stored.limit.upper)} {stored.unit}</strong>
          {!stored.limit.inclusive && <p className="small">Endpoints excluded</p>}</div>}
      </div>}
      {editable && run?.verdict && <a href="#measurement-settings" className="mobile-setup-link">Change pass limits ↓</a>}
      {run?.message && <p className={run.verdict === 'ERROR' ? 'field-error reading-message' : 'reading-message'}>{run.message}</p>}
      {run?.verdict === 'CANCELED' && <p className="small reading-message">Partial results · Run stopped by operator</p>}
      {samples.length > 0 ? <div className="reading-chart"><SamplePlot key={run?.id} instrument samples={samples} showStepId={recordedInputs.length > 1} /></div>
        : <div className="reading-empty">
          <span aria-hidden="true">∿</span>
          <p>{run ? run.verdict ? 'This run recorded no readings.' : 'Waiting for the first reading…' : 'No readings yet'}</p>
          {!run && workflow.steps.length > 0 && <p className="small">{input?.type === 'import_csv' ? 'Run the CSV replay to see the measurements here.' : 'Run the simulation to see the measurements here.'}</p>}
        </div>}
      {run?.verdict && <div className="reading-actions">
        {run.artifacts && <a className="report-link" href={`/api/runs/${run.id}/artifacts/report.html`} download="report.html">Download report (HTML)</a>}
        {run.artifacts && <details><summary>Other exports</summary><Exports run={run} includeHtml={false} /></details>}
      </div>}
      {!!run?.steps.length && <details className="reading-steps"><summary>Step results</summary>
        <ul>{run.steps.map(step => <li key={step.step_id}><span>{catalog[step.type]?.label ?? step.type} · {step.step_id}</span>
          <VerdictBadge value={step.status} />
          {step.message && <p className="small">{step.message}</p>}</li>)}</ul>
      </details>}
      <OperatorPanel key={projectId} projectId={projectId} workflow={workflow} update={update} steps={run?.workflow.steps ?? workflow.steps} samples={samples} />
    </section>

    <aside className="setup-panel" id="measurement-settings" tabIndex={-1} aria-label="Measurement settings">
      <h2>Measurement setup</h2>
      <dl className="setup-source">
        <dt>Data source</dt><dd>{input?.type === 'import_csv' ? (input.args.source_name || input.args.file) : inputs.length > 1 ? 'Multiple sources' : input ? 'Simulated meter' : 'No source configured'}</dd>
        <dd className="small muted">{sampleLabel}</dd>
      </dl>
      {input?.type === 'import_csv' && <>
        <button aria-expanded={changeCsv} onClick={() => setChangeCsv(!changeCsv)}>{changeCsv ? 'Cancel change' : 'Change CSV'}</button>
        {changeCsv && <CsvPicker projectId={projectId} bind={(file, column, source_name) => {
          update({...workflow, steps: workflow.steps.map(step => step.id === input.id ? {...input, args: {...input.args, file, column, source_name}} : step)})
          setChangeCsv(false)
        }} />}
      </>}
      {editable ? <fieldset className="setup-limits">
        <legend>Pass limits</legend>
        <div className="split">
          <Field label={`Lower limit (${lower.unit})`}><input type="number" step="any"
            value={Number.isNaN(lower.value) ? '' : lower.value}
            onChange={event => setLimit('lower', event.target.valueAsNumber)} /></Field>
          <Field label={`Upper limit (${upper.unit})`}><input type="number" step="any"
            value={Number.isNaN(upper.value) ? '' : upper.value}
            onChange={event => setLimit('upper', event.target.valueAsNumber)} /></Field>
        </div>
        <p className="small">{settingsChanged ? 'Run again to test these limits.' : 'Limits are saved when you run.'}</p>
      </fieldset> : <p className="small muted">{assertions.length ? 'Edit the workflow to change its checks.' : 'This workflow has no pass limits.'}</p>}
      <button onClick={edit}>{workflow.steps.length ? 'Open signal diagram' : 'Add your first step'}</button>
    </aside>
  </div>
}
