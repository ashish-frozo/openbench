import { useState } from 'react'
import type { ReactNode } from 'react'
import { units } from './model'
import type { Unit, Workflow } from './model'

type Preview = {
  file: string
  columns: string[]
  numeric_columns: string[]
  preview: string[][]
  row_count: number
}

export function CsvPicker({projectId, bind, children, submitLabel = 'Use CSV column', disabled = false}: {
  projectId?: string
  children?: ReactNode; submitLabel?: string; disabled?: boolean
  bind: (file: string, column: string, sourceName: string) => void
}) {
  const [file, setFile] = useState<File>()
  const [draft, setDraft] = useState<Preview>()
  const [column, setColumn] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function importFile() {
    if (!file) return
    setBusy(true)
    setError('')
    setDraft(undefined)
    try {
      if (file.size > 1_000_000) throw new Error('Choose a CSV file no larger than 1 MB.')
      const response = await fetch(projectId ? `/api/projects/${projectId}/data/csv` : '/api/data/csv', {
        method: 'POST',
        headers: {'Content-Type': 'text/csv', 'X-OpenBench': 'workspace'},
        body: file,
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error?.message ?? 'The selected CSV could not be read.')
      setDraft(data)
      setColumn(data.numeric_columns[0])
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure))
    } finally {
      setBusy(false)
    }
  }

  return <section aria-label="CSV import">
    <label className="field"><span>Choose CSV file</span><input type="file" accept=".csv,text/csv" disabled={busy || disabled}
      onChange={event => {setFile(event.target.files?.[0]); setDraft(undefined); setError('')}} /></label>
    <button disabled={!file || busy || disabled} onClick={() => void importFile()}>{busy ? 'Reading CSV…' : 'Import and preview CSV'}</button>
    {error && <p role="alert" className="field-error">{error}</p>}
    {draft && <div className="configuration">
      <p className="small">{draft.row_count} data rows · Preview of up to five rows</p>
      <div className="table-wrap"><table>
        <thead><tr>{draft.columns.map(name => <th key={name}>{name}</th>)}</tr></thead>
        <tbody>{draft.preview.map((row, index) => <tr key={index}>{row.map((cell, col) => <td key={col}>{cell}</td>)}</tr>)}</tbody>
      </table></div>
      <label className="field"><span>Numeric CSV column</span><select value={column} onChange={event => setColumn(event.target.value)}>
        {draft.numeric_columns.map(name => <option key={name}>{name}</option>)}</select></label>
      {children}
      <button disabled={disabled} onClick={() => {
        if (!file) return
        bind(draft.file, column, file.name)
        if (!children) setDraft(undefined)
      }}>{submitLabel}</button>
    </div>}
  </section>
}

export function CsvMeasurement({create, cancel, busy}: {create: (workflow: Workflow) => void; cancel: () => void; busy: boolean}) {
  const [unit, setUnit] = useState<Unit | ''>('')
  const [minimum, setMinimum] = useState('')
  const [maximum, setMaximum] = useState('')
  const [error, setError] = useState('')

  function submit(file: string, column: string, sourceName: string) {
    const lower = Number(minimum), upper = Number(maximum)
    if (!unit || !minimum.trim() || !maximum.trim() || !Number.isFinite(lower) || !Number.isFinite(upper) || lower > upper) {
      setError('Choose a unit and enter a valid lower and upper limit for the average.')
      return
    }
    create({
      schema_version: '1.0', id: 'csv-measurement', name: `CSV measurement · ${sourceName.slice(0, 120)}`,
      steps: [
        {id: 'readings', type: 'import_csv', args: {file, column, source_name: sourceName, unit}},
        {id: 'mean', type: 'aggregate', args: {input: {ref: 'readings.samples'}, operation: 'mean'}},
        {id: 'limits', type: 'assert_range', args: {input: {ref: 'mean.value'}, lower: {value: lower, unit}, upper: {value: upper, unit}, inclusive: true}},
      ],
    })
  }

  return <section className="configuration" aria-label="Set up a CSV measurement">
    <h2>Use my CSV</h2>
    <CsvPicker bind={submit} disabled={busy} submitLabel="Create measurement">
      <label className="field">Measurement unit<select value={unit} onChange={e => setUnit(e.target.value as Unit)}>
        <option value="">Choose a unit</option>{units.map(value => <option key={value}>{value}</option>)}</select></label>
      <fieldset className="setup-limits"><legend>Pass limits for the average</legend>
        <div className="split">
          <label className="field">Lower limit<input type="number" step="any" value={minimum} onChange={e => setMinimum(e.target.value)} /></label>
          <label className="field">Upper limit<input type="number" step="any" value={maximum} onChange={e => setMaximum(e.target.value)} /></label>
        </div>
      </fieldset>
    </CsvPicker>
    {error && <p role="alert">{error}</p>}
    <button disabled={busy} onClick={cancel}>Cancel CSV setup</button>
  </section>
}
