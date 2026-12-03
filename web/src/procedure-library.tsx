import { useEffect, useRef, useState } from 'react'
import { api } from './model'
import type { Workflow } from './model'
import { applyProcedure, asLibrary, captureProcedure, compatible, signals } from './procedures'
import type { Library, Port, Procedure } from './procedures'

const storage = 'openbench-procedure-library-v1'
const fileLimit = 131072

export function ProcedureLibrary({workflow, index, insert}: {
  workflow: Workflow; index: number; insert: (next: Workflow, index: number) => void
}) {
  const [procedures, setProcedures] = useState<Procedure[]>([])
  const [first, setFirst] = useState(1)
  const [last, setLast] = useState(1)
  const [draft, setDraft] = useState<Procedure>()
  const [selected, setSelected] = useState('')
  const [bindings, setBindings] = useState<Record<string, string>>({})
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(true)
  const current = useRef(workflow)
  current.current = workflow
  const selectedProcedure = procedures.find(procedure => procedure.name === selected)
  const available = signals(workflow.steps.slice(0, index))
  useEffect(() => {
    let active = true
    async function restore() {
      try {
        const raw = localStorage.getItem(storage)
        if (!raw) return
        const checked = await api<Library>('/procedures/validate', JSON.parse(raw))
        if (active) {
          setProcedures(checked.procedures)
          setSelected(checked.procedures[0].name)
        }
      } catch { if (active) setNotice('Could not load the saved procedure library.') }
      finally { if (active) setBusy(false) }
    }
    void restore()
    return () => { active = false }
  }, [])

  function select(name: string) { setSelected(name); setBindings({}) }

  async function action(operation: () => void | Promise<void>) {
    setNotice('')
    setBusy(true)
    try { await operation() }
    catch (error) { setNotice(error instanceof Error ? error.message : String(error)) }
    finally { setBusy(false) }
  }

  async function store(items: Procedure[]) {
    const library = asLibrary(items)
    if (new Blob([JSON.stringify(library)]).size > fileLimit) throw new Error('A procedure library can contain up to 128 KiB.')
    if (items.length) {
      const checked = await api<Library>('/procedures/validate', library)
      localStorage.setItem(storage, JSON.stringify(checked))
      setProcedures(checked.procedures)
    } else {
      localStorage.removeItem(storage)
      setProcedures([])
    }
  }

  function download() {
    const blob = new Blob([JSON.stringify(asLibrary(procedures))], {type: 'application/json'})
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'openbench-procedures.json'
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  function chosen(port: Procedure['inputs'][number]) {
    const choices = compatible(port, available)
    const binding = bindings[port.name]
    return choices.includes(binding) ? binding : choices.length === 1 ? choices[0] : ''
  }

  function namedPort(group: 'inputs' | 'outputs', port: Port, name: string) {
    if (draft) setDraft({...draft, [group]: draft[group].map(item => item.ref === port.ref ? {...item, name} : item)})
  }

  return <details className="procedure-library"><summary>Procedure library</summary>
    <details><summary>Create from workflow</summary>
      <div className="split">
        <label className="field">From step<input type="number" min="1" max={workflow.steps.length} value={first}
          onChange={e => {setFirst(e.target.valueAsNumber || 0); setDraft(undefined)}} /></label>
        <label className="field">Through step<input type="number" min="1" max={workflow.steps.length} value={last}
          onChange={e => {setLast(e.target.valueAsNumber || 0); setDraft(undefined)}} /></label>
      </div>
      <button disabled={busy || !workflow.steps.length} onClick={() => void action(() => {
        setDraft(captureProcedure(workflow, first - 1, last - 1, ''))
      })}>Review ports</button>
      {draft && <div className="configuration">
        <label className="field">Procedure name<input value={draft.name} maxLength={80} onChange={e => setDraft({...draft, name: e.target.value})} /></label>
        {(['inputs', 'outputs'] as const).flatMap(group => draft[group].map(port =>
          <label className="field" key={group + port.ref}>{group === 'inputs' ? 'Input' : 'Output'} name for {port.ref}
            <input maxLength={80} value={port.name} onChange={e => namedPort(group, port, e.target.value)} /></label>))}
        <button disabled={busy || !draft.name.trim()} onClick={() => void action(async () => {
          await store([...procedures, draft])
          select(draft.name.trim())
          setDraft(undefined)
          setNotice('Procedure saved.')
        })}>Save procedure</button>
      </div>}
    </details>
    <label className="field">Import procedure library<input type="file" accept=".json,application/json" disabled={busy}
      onChange={e => {
        const file = e.currentTarget.files?.[0]
        e.currentTarget.value = ''
        if (file) void action(async () => {
          if (file.size > fileLimit) throw new Error('Choose a procedure library up to 128 KiB.')
          const imported = await api<Library>('/procedures/validate', JSON.parse(await file.text()))
          await store([...procedures, ...imported.procedures])
          select(imported.procedures[0].name)
          setNotice(`Imported ${imported.procedures.length} procedure(s).`)
        })
      }} /></label>
    {!!procedures.length && <>
      <button onClick={download}>Export procedure library</button>
      <label className="field">Saved procedure<select value={selected} onChange={e => select(e.target.value)}>
        {procedures.map(p => <option key={p.name}>{p.name}</option>)}</select></label>
    </>}
    {selectedProcedure && <div className="configuration"><p className="small">{selectedProcedure.steps.length} blocks · insert at step {index + 1}</p>
      {selectedProcedure.inputs.map(port => <label key={port.ref} className="field">Bind {port.name}{port.unit ? ` (${port.unit})` : ''}
        <select value={chosen(port)} onChange={e => setBindings({...bindings, [port.name]: e.target.value})}>
          <option value="">Choose earlier output</option>
          {compatible(port, available).map(ref => <option key={ref}>{ref}</option>)}
        </select></label>)}
      <button disabled={busy || selectedProcedure.inputs.some(port => !chosen(port))} onClick={() => void action(async () => {
        const result = applyProcedure(workflow, selectedProcedure, index, Object.fromEntries(selectedProcedure.inputs.map(p => [p.name, chosen(p)])))
        await api('/workflows/validate', {workflow: result.workflow})
        if (current.current !== workflow) throw new Error('The workflow changed. Review the bindings and insert again.')
        insert(result.workflow, index)
        setNotice('Procedure inserted. ' + result.outputs.map(p => p.name + ' → ' + p.ref).join(' · '))
      })}>Insert procedure</button>
      <button className="subtle" disabled={busy} onClick={() => void action(async () => {
        const rest = procedures.filter(p => p.name !== selected)
        await store(rest)
        select(rest[0]?.name ?? '')
        setNotice('Procedure removed from this browser.')
      })}>Remove procedure</button>
    </div>}
    {notice && <p className="small" role="status">{notice}</p>}
  </details>
}
