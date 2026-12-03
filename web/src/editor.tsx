import type { ReactNode } from 'react'
import { CsvPicker } from './data'
import { catalog, operations, quantities, statisticSettings, stepSummary, text, units } from './model'
import type { Args, Fixture, Issue, Limit, Operation, Parameter, Quantity, Step, StepResult, Unit, Workflow } from './model'

export function Field({label, children}: {label: string; children: ReactNode}) {
  return <label className="field"><span>{label}</span>{children}</label>
}

export function StepInspector({inline, projectId, step, index, workflow, issues, result, update, updateParameter, remove}: {
  inline: boolean; projectId: string; step: Step; index: number; workflow: Workflow; issues: Issue[]; result?: StepResult
  update: (step: Step) => void; updateParameter: (name: string, value: number) => void; remove: () => void
}) {
  const earlier = workflow.steps.slice(0, index).filter(item => item.enabled !== false)
  const checks = earlier.filter(item => item.type === 'assert_range' || (item.type === 'measure' && item.args.until))
  const samples = earlier.filter(item => item.type === 'measure' || item.type === 'import_csv')
    .map(item => `${item.id}.samples`)
  const values = earlier.filter(item => item.type === 'aggregate' || item.type === 'scale_offset').map(item => `${item.id}.value`)
  const modify = (patch: Partial<Args[Step['type']]>) => update({...step, args: {...step.args, ...patch}} as Step)
  const reference = (options: string[], value: string, onChange: (value: string) => void, label = 'Input') => (
    <Field label={label}><select value={value} onChange={event => onChange(event.target.value)}>
      <option value="">Select an earlier output</option>
      {value && !options.includes(value) && <option>{value}</option>}
      {options.map(option => <option key={option}>{option}</option>)}
    </select></Field>
  )
  const numeric = (label: string, value: number, onChange: (value: number) => void, min = 0) => (
    <Field label={label}><input type="number" min={min} value={Number.isNaN(value) ? '' : value}
      onChange={event => onChange(event.target.valueAsNumber)} /></Field>
  )
  const unitSelect = (value: Unit, onChange: (unit: Unit) => void) => (
    <Field label="Unit"><select value={value} onChange={event => onChange(event.target.value as Unit)}>
      {units.map(unit => <option key={unit}>{unit}</option>)}
    </select></Field>
  )
  const limit = (name: 'lower' | 'upper', bound: Limit) => {
    const title = name === 'lower' ? 'Lower limit' : 'Upper limit'
    const params = Object.keys(workflow.parameters ?? {})
    return <fieldset className="limit"><legend>{title}</legend>
      <Field label="Source"><select value={'param' in bound ? bound.param : ''} onChange={event => {
        const param = event.target.value
        modify({[name]: param ? {param} : {value: workflow.parameters?.['param' in bound ? bound.param : '']?.default ?? 0,
          unit: workflow.parameters?.['param' in bound ? bound.param : '']?.unit ?? 'V'}})
      }}>
        <option value="">Fixed value</option>
        {params.map(param => <option key={param}>{param}</option>)}
      </select></Field>
      {'value' in bound && <div className="split">
        <Field label={title}><input type="number" step="any" value={Number.isNaN(bound.value) ? '' : bound.value}
          onChange={event => modify({[name]: {...bound, value: event.target.valueAsNumber}})} /></Field>
        {unitSelect(bound.unit, unit => modify({[name]: {...bound, unit}}))}
      </div>}
      {'param' in bound && workflow.parameters?.[bound.param] &&
        <Field label={`${title} (${workflow.parameters[bound.param].unit})`}><input type="number" step="any"
          value={Number.isNaN(workflow.parameters[bound.param].default) ? '' : workflow.parameters[bound.param].default}
          onChange={event => updateParameter(bound.param, event.target.valueAsNumber)} /></Field>}
    </fieldset>
  }
  let options: ReactNode
  switch (step.type) {
    case 'measure': options = <>
      <Field label="Resource"><select value={step.resource} onChange={event => update({...step, resource: event.target.value})}>
        {!workflow.resources?.[step.resource] && <option value={step.resource}>Select resource</option>}
        {Object.keys(workflow.resources ?? {}).map(name => <option key={name}>{name}</option>)}
      </select></Field>
      <Field label="Quantity"><select value={step.args.quantity}
        onChange={event => modify({quantity: event.target.value as Quantity})}>
        {Object.entries(quantities).map(([quantity, unit]) =>
          <option key={quantity} value={quantity}>{quantity.replace('_', ' ')} ({unit})</option>)}
      </select></Field>
      {numeric(step.args.until ? 'Maximum readings' : 'Readings', step.args.count, count => modify({count}), 1)}
      {numeric('Interval (ms)', step.args.interval_ms, interval_ms => modify({interval_ms}))}
      <label className="check"><input type="checkbox" checked={!!step.args.until} onChange={event =>
        modify({until: event.target.checked ? {lower: 0, upper: 0} : undefined})} /> Stop when a reading is in range</label>
      {step.args.until && <div className="split">
        {(['lower', 'upper'] as const).map(key => <Field key={key} label={`Stop ${key} (${quantities[step.args.quantity]})`}>
          <input type="number" step="any" value={Number.isNaN(step.args.until![key]) ? '' : step.args.until![key]}
            onChange={event => modify({until: {...step.args.until!, [key]: event.target.valueAsNumber}})} />
        </Field>)}
      </div>}
    </>; break
    case 'import_csv': options = <>
      <CsvPicker key={step.id} projectId={projectId} bind={(file, column, source_name) => modify({file, column, source_name})} />
      <Field label="Project CSV file"><input placeholder="temperature.csv" value={step.args.file}
        onChange={event => modify({file: event.target.value, source_name: undefined})} /></Field>
      <Field label="Column"><input value={step.args.column} onChange={event => modify({column: event.target.value})} /></Field>
      {unitSelect(step.args.unit, unit => modify({unit}))}
    </>; break
    case 'aggregate': options = <>
      {reference(samples, step.args.input.ref, ref => modify({input: {ref}}))}
      <Field label="Statistic"><select value={step.args.operation} onChange={event => {
        const operation = event.target.value as Operation
        const defaults = Object.fromEntries(Object.entries(statisticSettings[operation] ?? {})
          .map(([key, [, value]]) => [key, value]))
        update({...step, args: {operation, input: step.args.input, ...defaults}})
      }}>
        {Object.entries(operations).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></Field>
      {Object.entries(statisticSettings[step.args.operation] ?? {}).map(([key, [label, fallback]]) => {
        const value = step.args[key as keyof typeof step.args]
        return <Field key={key} label={label}><input type="number" step="any"
          value={typeof value === 'number' ? (Number.isNaN(value) ? '' : value) : fallback}
          onChange={event => modify({[key]: event.target.valueAsNumber})} /></Field>
      })}
    </>; break
    case 'scale_offset': options = <>
      {reference(values, step.args.input.ref, ref => modify({input: {ref}}))}
      <Field label="Scale factor"><input type="number" step="any" value={Number.isNaN(step.args.scale) ? '' : step.args.scale}
        onChange={event => modify({scale: event.target.valueAsNumber})} /></Field>
      <Field label="Offset"><input type="number" step="any" value={Number.isNaN(step.args.offset.value) ? '' : step.args.offset.value}
        onChange={event => modify({offset: {...step.args.offset, value: event.target.valueAsNumber}})} /></Field>
      {unitSelect(step.args.offset.unit, unit => modify({offset: {...step.args.offset, unit}}))}
    </>; break
    case 'assert_range': options = <>
      {reference(values, step.args.input.ref, ref => modify({input: {ref}}))}
      {limit('lower', step.args.lower)}{limit('upper', step.args.upper)}
      <label className="check"><input type="checkbox" checked={step.args.inclusive}
        onChange={event => modify({inclusive: event.target.checked})} /> Include endpoints</label>
    </>; break
    case 'wait': options = numeric('Duration (ms)', step.args.duration_ms, duration_ms => modify({duration_ms})); break
    case 'note': options = <Field label="Note"><textarea value={step.args.text}
      onChange={event => modify({text: event.target.value})} /></Field>; break
    case 'annotate': options = <>
      {reference([...samples, ...values], step.args.source.ref, ref => modify({source: {ref}}), 'Source output')}
      <Field label="Annotation"><input value={step.args.label} onChange={event => modify({label: event.target.value})} /></Field>
    </>; break
    case 'report': options = <Field label="Report title"><input value={step.args.title ?? ''}
      onChange={event => modify({title: event.target.value})} /></Field>; break
  }
  return <>
    {!inline && <div className="inspector-title"><span className="step-icon" aria-hidden="true">{catalog[step.type].icon}</span>
      <div><h2>{catalog[step.type].label}</h2><p className="small mono">{step.id}</p></div></div>}
    {options}
    {(step.when || checks.length > 0) && <Field label="Run this block">
      <select value={step.when ? step.when.check + ':' + step.when.status : ''} onChange={event => {
        const [check, status] = event.target.value.split(':')
        update({...step, when: check ? {check, status: status as 'PASS' | 'FAIL'} : undefined})
      }}>
        <option value="">Always</option>
        {step.when && !checks.some(item => item.id === step.when!.check) &&
          <option value={step.when.check + ':' + step.when.status}>Missing check · {step.when.check}</option>}
        {checks.flatMap(item => ['PASS', 'FAIL'].map(status =>
          <option key={item.id + status} value={item.id + ':' + status}>If {item.id} {status === 'PASS' ? 'passes' : 'fails'}</option>))}
      </select></Field>}
    {issues.map(issue => <p key={issue.field_path + issue.message} className="field-error">{issue.message}</p>)}
    {result && <section className="inspection-result"><h3>Last result · {result.status}</h3>
      <p>{result.output && typeof result.output === 'object' && 'count' in result.output
        ? `${text(result.output.count)} readings` : `${text(result.output)} ${result.unit ?? ''}`}</p>
      {result.limit && <p>{result.limit.lower}–{result.limit.upper} {result.unit} · {result.limit.inclusive ? 'inclusive' : 'exclusive'}</p>}
      {result.message && <p>{result.message}</p>}
    </section>}
    <details><summary>Advanced</summary>
      <Field label="Step label"><input placeholder={catalog[step.type].label} value={step.label ?? ''}
        onChange={event => update({...step, label: event.target.value})} /></Field>
      <Field label="Step ID"><input value={step.id} onChange={event => update({...step, id: event.target.value})} /></Field>
      {numeric('Timeout (ms)', step.timeout_ms ?? 2000, timeout_ms => update({...step, timeout_ms}), 1)}
      <label className="check"><input type="checkbox" checked={step.enabled !== false}
        onChange={event => update({...step, enabled: event.target.checked})} /> Step enabled</label>
      <button className="subtle danger" onClick={remove}>Remove step</button>
    </details>
  </>
}

export function ResourceEditor({workflow, fixtures, update}: {
  workflow: Workflow; fixtures: Fixture[]; update: (workflow: Workflow) => void
}) {
  const resources = workflow.resources ?? {}
  const parameters = workflow.parameters ?? {}
  const modifyParam = (key: string, parameter: Parameter) =>
    update({...workflow, parameters: {...parameters, [key]: parameter}})
  const nextName = (prefix: string, current: object) => {
    let index = 1
    while (`${prefix}-${index}` in current) index++
    return `${prefix}-${index}`
  }
  return <div className="config-content">
    <h2>Resources</h2><p className="muted">Logical aliases connect steps to synthetic fixtures.</p>
    {Object.entries(resources).map(([alias, resource]) => <div className="configuration" key={alias}>
      <h3 className="mono">{alias}</h3>
      <Field label={`Fixture for ${alias}`}><select value={resource.fixture}
        onChange={event => update({...workflow, resources: {...resources, [alias]: {...resource, fixture: event.target.value}}})}>
        {fixtures.map(fixture => <option key={fixture.id} value={fixture.id}>{fixture.id} · {fixture.unit}</option>)}
      </select></Field>
      <button className="subtle danger" onClick={() => {
        const next = {...resources}
        delete next[alias]
        update({...workflow, resources: next})
      }}>Remove {alias}</button>
    </div>)}
    <button onClick={() => update({...workflow, resources: {...resources,
      [nextName('meter', resources)]: {adapter: 'simulated-meter', fixture: 'voltage-normal-v1'},
    }})}>Add simulator resource</button>
    <p className="small muted">Live (read-only) · No approved adapter available</p>
    <details><summary>Experimental SDM3055 meter preview</summary>
      <p>At the bench, preview the last stored DC reading over wired LAN from an interactive terminal.</p>
      <code>openbench meter-preview &lt;private-meter-ip&gt;</code>
      <p className="small muted">Requires the bench extra. Physical validation is pending.</p>
    </details>
    <hr /><h2>Parameters</h2><p className="muted">Reusable typed values for assertion limits.</p>
    {Object.entries(parameters).map(([key, parameter]) => <div className="configuration" key={key}>
      <h3 className="mono">{key}</h3><div className="split">
        <Field label={`Value for ${key}`}><input type="number" step="any" value={Number.isNaN(parameter.default) ? '' : parameter.default}
          onChange={event => modifyParam(key, {...parameter, default: event.target.valueAsNumber})} /></Field>
        <Field label={`Unit for ${key}`}><select value={parameter.unit}
          onChange={event => modifyParam(key, {...parameter, unit: event.target.value as Unit})}>
          {units.map(unit => <option key={unit}>{unit}</option>)}
        </select></Field>
      </div>
      <button className="subtle danger" onClick={() => {
        const next = {...parameters}
        delete next[key]
        update({...workflow, parameters: next})
      }}>Remove {key}</button>
    </div>)}
    <button onClick={() => update({...workflow, parameters: {...parameters,
      [nextName('limit', parameters)]: {type: 'number', default: 0, unit: 'V'},
    }})}>Add numeric parameter</button>
  </div>
}

function outputRef(step: Step) {
  if (step.type === 'measure' || step.type === 'import_csv') return step.id + '.samples'
  if (step.type === 'aggregate' || step.type === 'scale_offset') return step.id + '.value'
  return ''
}

export function FlowView({workflow, selected, select, update}: {
  workflow: Workflow; selected: number; select: (index: number) => void; update: (workflow: Workflow) => void
}) {
  const outputs = workflow.steps.map(outputRef)
  const links = workflow.steps.map(step => 'input' in step.args ? step.args.input.ref :
    'source' in step.args ? step.args.source.ref : undefined)
  function connect(index: number, ref: string) {
    const step = workflow.steps[index]
    let next: Step
    if (step.type === 'annotate') next = {...step, args: {...step.args, source: {ref}}}
    else if (step.type === 'aggregate') next = {...step, args: {...step.args, input: {ref}}}
    else if (step.type === 'scale_offset') next = {...step, args: {...step.args, input: {ref}}}
    else if (step.type === 'assert_range') next = {...step, args: {...step.args, input: {ref}}}
    else return
    update({...workflow, steps: workflow.steps.with(index, next)})
  }
  if (!workflow.steps.length) return null
  return <section className="signal-board" aria-label="Signal diagram">
    <header><strong>Signal diagram</strong><p className="small muted">Steps run from top to bottom. Wires show which output each step reads.</p></header>
    <div className="signal-layout">
      <svg className="signal-wires" width="42" height={workflow.steps.length * 112} aria-hidden="true">
        {links.map((ref, target) => {
          const source = ref ? outputs.indexOf(ref) : -1
          if (source < 0 || source >= target) return null
          const lane = 5 + (source % 4) * 8
          const from = source * 112 + 37
          const to = target * 112 + 66
          return <g key={target} className={selected === source || selected === target ? 'lit-wire' : ''}>
            <path d={`M42 ${from} H${lane} V${to} H42`} /><circle cx="39" cy={to} r="3" />
          </g>
        })}
      </svg>
      <ol>{workflow.steps.map((step, index) => {
        const ref = links[index]
        const compatible = outputs.slice(0, index).filter((out, source) => out && workflow.steps[source].enabled !== false &&
          (step.type === 'annotate' || (step.type === 'aggregate' ? out.endsWith('.samples') : out.endsWith('.value'))))
        return <li key={index} className={selected === index ? 'picked-node' : undefined}>
          <button className="signal-node" aria-pressed={selected === index} onClick={() => select(index)}>
            <span className="signal-icon" aria-hidden="true">{catalog[step.type].icon}</span>
            <span><strong>{step.label || catalog[step.type].label}</strong><small>{step.id}{step.enabled === false && ' · Disabled'}</small></span>
          </button>
          {ref !== undefined ? <label className="signal-input"><select aria-label={`Input for ${step.id}`} value={ref} onChange={event => connect(index, event.target.value)}>
              {!compatible.includes(ref) && <option value={ref}>{ref || 'Choose an output'}</option>}
              {compatible.map(out => <option key={out} value={out}>Reads {out}</option>)}
            </select></label> : <small className="signal-output">{outputs[index] || stepSummary(step)}</small>}
        </li>
      })}</ol>
    </div>
  </section>
}
