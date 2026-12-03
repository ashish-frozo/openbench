import { useState } from 'react'
import { text } from './model'
import type { Sample, Step, Workflow } from './model'
import { linearFit, movingAverage, spectrum } from './signal-analysis'
import './operator-panel.css'

const modes = {reading: 'Numeric reading', gauge: 'Range gauge', parameter: 'Parameter control', trace: 'Signal chart', filter: 'Moving average', spectrum: 'Amplitude spectrum', fit: 'Linear fit'}
type Mode = keyof typeof modes
type Tile = {id: string; mode: Mode; source: string; window: number; wide?: boolean}

function readLayout(key: string): Tile[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(key) ?? '[]')
    return Array.isArray(stored) ? stored.filter(item => item && typeof item.id === 'string' &&
      Object.hasOwn(modes, item.mode) && typeof item.source === 'string' &&
      Number.isInteger(item.window) && item.window >= 1 && item.window <= 10000).slice(0, 12) : []
  } catch { return [] }
}

function Trace({values, axis, unit, series}: {values: number[]; axis: string; unit: string; series?: number[]}) {
  const low = Math.min(...values, ...(series ?? []))
  const high = Math.max(...values, ...(series ?? []))
  if (!Number.isFinite(low) || !Number.isFinite(high)) return <p>Result exceeds numeric range.</p>
  const scale = Math.max(Math.abs(low), Math.abs(high)) || 1
  const span = (high / scale - low / scale) || 1
  function path(data: number[]) {
    const points: string[] = []
    const bucket = Math.max(1, Math.ceil(data.length / 180))
    function point(i: number) {
      const x = 4 + 292 * i / Math.max(1, data.length - 1)
      const y = high === low ? 45 : 86 - 80 * (data[i] / scale - low / scale) / span
      points.push(x.toFixed(2) + ',' + y.toFixed(2))
    }
    for (let start = 0; start < data.length; start += bucket) {
      let min = start
      let max = start
      for (let i = start + 1; i < Math.min(start + bucket, data.length); i++) {
        if (data[i] < data[min]) min = i
        if (data[i] > data[max]) max = i
      }
      point(Math.min(min, max))
      if (min !== max) point(Math.max(min, max))
    }
    point(data.length - 1)
    return points.join(' ')
  }
  return <figure className="panel-trace"><svg viewBox="0 0 300 90" role="img" aria-label={`${axis}, range ${text(low)} to ${text(high)} ${unit}`}>
    {[6, 46, 86].map(y => <path key={y} d={`M4 ${y}H296`} className="panel-grid-line" />)}
    <polyline points={path(values)} className="panel-signal-line" />
    {series && <polyline points={path(series)} className="panel-fit-line" />}
  </svg><figcaption>{axis} · {text(low)}–{text(high)} {unit}</figcaption></figure>
}

function SignalTile({tile, points, source}: {tile: Tile; points: Sample[]; source?: Step}) {
  if (!points.length) return <p className="small muted">Waiting for readings from {tile.source}.</p>
  const values = points.map(sample => sample.value)
  const unit = points[0].unit
  if (tile.mode === 'reading') return <strong className="panel-reading">{text(values.at(-1))} <small>{unit}</small></strong>
  if (tile.mode === 'gauge') {
    const value = values[values.length - 1]
    const min = Math.min(...values)
    const max = Math.max(...values)
    return <><strong className="panel-reading">{text(value)} <small>{unit}</small></strong>
      {min < max && <meter className="panel-gauge" min={min} max={max} value={value} aria-label="Latest reading within observed range" />}
      <p className="small">Observed range {text(min)}–{text(max)} {unit}</p></>
  }
  const axis = 'Sample 1–' + values.length
  if (tile.mode === 'trace') return <Trace values={values} axis={axis} unit={unit} />
  if (tile.mode === 'filter') return <Trace values={movingAverage(values, tile.window)} axis={axis} unit={unit} />
  if (values.length < 2) return <p className="small muted">At least two readings are needed.</p>
  if (tile.mode === 'fit') {
    const fit = linearFit(values)
    return <><p>Slope {text(fit.slope)} {unit}/sample · R² {fit.rSquared === null ? 'undefined' : text(fit.rSquared)}</p>
      <Trace values={values} series={fit.fitted} axis={axis + ' · dashed fit'} unit={unit} /></>
  }
  const amplitudes = spectrum(values)
  const interval = source?.type === 'measure' ? source.args.interval_ms : 0
  const nyquist = interval > 0 ? 500 / interval : .5
  const frequencyUnit = interval > 0 ? 'Hz (configured rate)' : 'cycles/sample'
  const peak = amplitudes.indexOf(Math.max(...amplitudes))
  return <><p>Peak {text(peak * nyquist / (amplitudes.length - 1))} {frequencyUnit} · {text(amplitudes[peak])} {unit}</p>
    <Trace values={amplitudes} axis={`Frequency 0–${text(nyquist)} ${frequencyUnit}`} unit={unit} /></>
}

export function OperatorPanel({projectId, steps, samples, workflow, update}: {
  projectId: string; steps: Step[]; samples: Sample[]; workflow: Workflow; update: (workflow: Workflow) => void
}) {
  const key = 'openbench-panel-v1-' + projectId
  const [tiles, setTiles] = useState(() => readLayout(key))
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState('')
  const sources = [...new Set([...steps.filter(s => s.type === 'measure' || s.type === 'import_csv').map(s => s.id), ...samples.map(s => s.step_id)])]
  const parameters = workflow.parameters ?? {}
  const parameterNames = Object.keys(parameters)
  function save(next: Tile[]) {
    setTiles(next)
    try { localStorage.setItem(key, JSON.stringify(next)); setError('') }
    catch { setError('The panel is available for this session. Browser storage could not save it.') }
  }
  function edit(tile: Tile, patch: Partial<Tile>) {
    save(tiles.map(item => item.id === tile.id ? {...tile, ...patch} : item))
  }
  function move(index: number, offset: number) {
    const next = tiles.slice()
    next.splice(index + offset, 0, ...next.splice(index, 1))
    save(next)
  }
  return <section className="operator-panel" aria-label="Operator panel">
    <div className="panel-toolbar"><h2>Operator panel</h2>
      <button onClick={() => setEditing(!editing)} aria-expanded={editing}>{editing ? 'Finish layout' : 'Customize panel'}</button></div>
    {error && <p role="status">{error}</p>}
    {editing && <div className="panel-toolbar"><span className="small">Bind each display to a measurement. Layout saves in this browser.</span>
      <button disabled={(!sources.length && !parameterNames.length) || tiles.length >= 12} onClick={() => save([...tiles,
        {id: crypto.randomUUID(), mode: sources.length ? 'reading' : 'parameter', source: sources[0] ?? parameterNames[0], window: 3}])}>Add display</button></div>}
    <div className="panel-tiles">{tiles.map((tile, index) =>
      <section className={tile.wide ? "panel-tile panel-wide" : "panel-tile"} key={tile.id} aria-label={`Display ${index + 1}`}>
        {editing ? <div className="tile-controls"><label>Display type<select value={tile.mode} onChange={e => {
          const mode = e.target.value as Mode
          const options = mode === 'parameter' ? parameterNames : sources
          edit(tile, {mode, source: options.includes(tile.source) ? tile.source : options[0]})
        }}>
          {Object.entries(modes).map(([value, label]) => <option key={value} value={value}
            disabled={value === 'parameter' ? !parameterNames.length : !sources.length}>{label}</option>)}</select></label>
          <label>{tile.mode === 'parameter' ? 'Workflow parameter' : 'Signal source'}<select value={tile.source} onChange={e => edit(tile, {source: e.target.value})}>
            {!(tile.mode === 'parameter' ? parameterNames : sources).includes(tile.source) && <option value={tile.source}>{tile.source} (unavailable)</option>}
            {(tile.mode === 'parameter' ? parameterNames : sources).map(id => <option key={id}>{id}</option>)}</select></label>
          <label className="check"><input type="checkbox" checked={tile.wide === true}
            onChange={e => edit(tile, {wide: e.target.checked})} /> Full row</label>
          {tile.mode === 'filter' && <label>Window (samples)<input type="number" min="1" max="10000"
            value={tile.window} onChange={e => {const n = e.target.valueAsNumber; if (Number.isInteger(n) && n >= 1 && n <= 10000) edit(tile, {window: n})}} /></label>}
          <div className="inline"><button aria-label="Move display earlier" disabled={!index} onClick={() => move(index, -1)}>↑</button>
            <button aria-label="Move display later" disabled={index === tiles.length - 1} onClick={() => move(index, 1)}>↓</button>
            <button onClick={() => save(tiles.filter(item => item.id !== tile.id))}>Remove display</button></div></div>
          : <h3>{modes[tile.mode]} · {tile.source}{tile.mode === 'filter' ? ` · ${tile.window} samples` : ''}</h3>}
        {tile.mode === 'parameter' ? Object.hasOwn(parameters, tile.source)
          ? <label className="field">{tile.source} ({parameters[tile.source].unit}) · next run
            <input type="number" step="any" value={Number.isNaN(parameters[tile.source].default) ? '' : parameters[tile.source].default}
              onChange={e => update({...workflow, parameters: {...parameters,
                [tile.source]: {...parameters[tile.source], default: e.target.valueAsNumber}}})} /></label>
          : <p className="small">Parameter unavailable in this workflow.</p>
          : <SignalTile tile={tile} points={samples.filter(s => s.step_id === tile.source)} source={steps.find(s => s.id === tile.source)} />}
      </section>)}</div>
  </section>
}
