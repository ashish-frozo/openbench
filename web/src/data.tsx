import { useState } from 'react'

type Preview = {
  file: string
  columns: string[]
  numeric_columns: string[]
  preview: string[][]
  row_count: number
}

export function CsvPicker({projectId, bind}: {
  projectId: string
  bind: (file: string, column: string) => void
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
      const response = await fetch(`/api/projects/${projectId}/data/csv`, {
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
    <label className="field"><span>Choose CSV file</span><input type="file" accept=".csv,text/csv" disabled={busy}
      onChange={event => {setFile(event.target.files?.[0]); setDraft(undefined); setError('')}} /></label>
    <button disabled={!file || busy} onClick={() => void importFile()}>{busy ? 'Reading CSV…' : 'Import and preview CSV'}</button>
    {error && <p role="alert" className="field-error">{error}</p>}
    {draft && <div className="configuration">
      <p className="small">{draft.row_count} data rows · Preview of up to five rows</p>
      <div className="table-wrap"><table>
        <thead><tr>{draft.columns.map(name => <th key={name}>{name}</th>)}</tr></thead>
        <tbody>{draft.preview.map((row, index) => <tr key={index}>{row.map((cell, col) => <td key={col}>{cell}</td>)}</tr>)}</tbody>
      </table></div>
      <label className="field"><span>Numeric CSV column</span><select value={column} onChange={event => setColumn(event.target.value)}>
        {draft.numeric_columns.map(name => <option key={name}>{name}</option>)}</select></label>
      <button onClick={() => {bind(draft.file, column); setDraft(undefined)}}>Use CSV column</button>
    </div>}
  </section>
}
