import { CsvMeasurement } from './data'
import { WorkflowChanges } from './workflow-changes'
import { ProcedureLibrary } from './procedure-library'
import { captureBlock, insertBlock } from './blocks'
import { RepeatGroup } from './control'
import type { Block } from './blocks'
import { useCallback, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ApiError, api, catalog, makeStep, stepSummary, terminal } from './model'
import type { Fixture, Issue, Project, ProjectItem, Run, RunEvent, RunRow, StepType, Template, Workflow } from './model'
import { Field, FlowView, ResourceEditor, StepInspector } from './editor'
import { History, RunConsole, VerdictBadge } from './results'
import { Copilot } from './copilot'
import { DebugPause } from './debug'
import { GuidedRun } from './guided'
import './style.css'

type View = 'Run' | 'History' | 'Workflow' | 'Resources' | 'Templates'

function App() {
  const [projects, setProjects] = useState<ProjectItem[]>([])
  const [templates, setTemplates] = useState<Template[]>([])
  const [fixtures, setFixtures] = useState<Fixture[]>([])
  const [project, setProject] = useState<Project>()
  const [workflow, setWorkflow] = useState<Workflow>()
  const [view, setView] = useState<View>('Run')
  const [compareRun, setCompareRun] = useState(false)
  const [format, setFormat] = useState<'Blocks' | 'Flow'>('Blocks')
  const [inspect, setInspect] = useState<'Inspector' | 'Copilot'>('Inspector')
  const [selected, setSelected] = useState(0)
  const [evidenceStep, setEvidenceStep] = useState<string>()
  const [validationPending, setValidationPending] = useState(false)
  const [search, setSearch] = useState('')
  const [blocks, setBlocks] = useState<Block[]>(() => {
    try { return JSON.parse(localStorage.getItem('openbench-blocks') ?? '[]') }
    catch { return [] }
  })
  const [blockName, setBlockName] = useState('')
  const [blockFirst, setBlockFirst] = useState(1)
  const [blockLast, setBlockLast] = useState(1)
  const [blockNotice, setBlockNotice] = useState('')
  const [insertion, setInsertion] = useState<number | null>(null)
  const [run, setRun] = useState<Run | null>(null)
  const [events, setEvents] = useState<RunEvent[]>([])
  const [history, setHistory] = useState<RunRow[]>([])
  const [past, setPast] = useState<Workflow[]>([])
  const [future, setFuture] = useState<Workflow[]>([])
  const [issues, setIssues] = useState<Issue[]>([])
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [help, setHelp] = useState(false)
  const [theme, setTheme] = useState(() => localStorage.getItem('openbench-theme') ?? 'system')
  const [csvSetup, setCsvSetup] = useState(false)
  const [importFile, setImportFile] = useState<File>()
  const file = useRef<HTMLInputElement>(null)
  const drag = useRef<number | null>(null)
  const dirty = !!workflow && JSON.stringify(workflow) !== JSON.stringify(project?.workflow)
  const activeId = run && !terminal(run) ? run.id : null
  const guided = view === 'Run' || view === 'History'
  const projectId = project?.id
  const currentStep = workflow?.steps[selected]
  const displayedWorkflow = view === 'Run' && run ? run.workflow : workflow
  const activeSources = displayedWorkflow?.steps.filter(step => step.enabled !== false) ?? []
  const usesCsv = activeSources.some(step => step.type === 'import_csv')
  const mixed = usesCsv && activeSources.some(step => step.type === 'measure')
  const replayDraft = workflow?.steps.some(step => step.type === 'import_csv' && step.enabled !== false)
    && !workflow.steps.some(step => step.type === 'measure' && step.enabled !== false)


  const showError = useCallback((error: unknown) => {
    if (error instanceof ApiError) setIssues(error.issues)
    setMessage(error instanceof Error ? error.message : String(error))
  }, [])

  const refreshHistory = useCallback(async (id: string) => {
    const rows = await api<RunRow[]>(`/projects/${id}/runs`)
    setHistory(rows)
    return rows
  }, [])

  const openProject = useCallback(async (next: Project) => {
    setProject(next)
    setCsvSetup(false)
    setCompareRun(false)
    setWorkflow(next.workflow)
    setPast([])
    setFuture([])
    setIssues([])
    setMessage('')
    setRun(null)
    setEvents([])
    setSelected(0)
    setBlockFirst(1)
    setBlockLast(1)
    setBlockNotice('')
    setInsertion(null)
    setEvidenceStep(undefined)
    setView('Run')
    setFormat('Blocks')
    setInspect('Inspector')
    localStorage.setItem('openbench-project', next.id)
    setProjects(current => [next, ...current.filter(item => item.id !== next.id)])
    const rows = await refreshHistory(next.id)
    const remembered = localStorage.getItem(`openbench-run-${next.id}`)
    const chosen = rows.find(row => !terminal(row)) ?? rows.find(row => row.id === remembered)
    if (chosen) setRun(await api<Run>(`/runs/${chosen.id}`))
  }, [refreshHistory])

  useEffect(() => {
    void Promise.all([api<ProjectItem[]>('/projects'), api<Template[]>('/templates'), api<Fixture[]>('/fixtures')])
      .then(async ([items, starter, profiles]) => {
        setProjects(items)
        setTemplates(starter)
        setFixtures(profiles)
        const remembered = items.find(item => item.id === localStorage.getItem('openbench-project'))
        if (remembered) await openProject(await api<Project>(`/projects/${remembered.id}/workflow`))
      }).catch(showError).finally(() => setLoading(false))
  }, [openProject, showError])

  useEffect(() => {
    if (!workflow || !dirty) {
      setValidationPending(false)
      return
    }
    let settled = false
    setValidationPending(true)
    const timer = window.setTimeout(() => {
      void api('/workflows/validate', {workflow})
        .then(() => {if (!settled) setIssues([])})
        .catch(error => {if (!settled) showError(error)})
        .finally(() => {if (!settled) setValidationPending(false)})
    }, 240)
    return () => {
      settled = true
      window.clearTimeout(timer)
    }
  }, [workflow, dirty, showError])

  useEffect(() => {
    const listener = (event: BeforeUnloadEvent) => {
      if (dirty) event.preventDefault()
    }
    window.addEventListener('beforeunload', listener)
    return () => window.removeEventListener('beforeunload', listener)
  }, [dirty])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('openbench-theme', theme)
  }, [theme])

  useEffect(() => {
    if (!activeId || !projectId) return
    let disposed = false
    let completed = false
    let timer = 0
    let cursor = 0
    let queued: RunEvent[] = []
    let polling = 0
    const stream = new EventSource(`/api/runs/${activeId}/events`)
    const flush = () => {
      const pending = queued
      queued = []
      timer = 0
      if (!disposed && pending.length) setEvents(current => [...current, ...pending])
    }
    const finish = async (existing?: Run) => {
      if (completed || disposed) return
      const latest = existing ?? await api<Run>(`/runs/${activeId}`)
      if (!terminal(latest) || disposed || completed) return
      completed = true
      stream.close()
      setRun(latest)
      await refreshHistory(projectId)
    }
    const append = (event: RunEvent) => {
      if (event.seq <= cursor) return
      cursor = event.seq
      queued.push(event)
      if (!timer) timer = window.setTimeout(flush, 100)
    }
    stream.onmessage = messageEvent => {
      const event = JSON.parse(messageEvent.data) as RunEvent
      append(event)
      if (event.type === 'run_finished') void finish().catch(showError)
    }
    stream.onerror = () => {
      if (polling || completed) return
      const poll = async () => {
        const latest = await api<Run>(`/runs/${activeId}`)
        if (disposed || completed) return
        latest.events.forEach(append)
        await finish(latest)
      }
      polling = window.setInterval(() => void poll().catch(showError), 1000)
      void poll().catch(showError)
    }
    return () => {
      disposed = true
      stream.close()
      window.clearTimeout(timer)
      window.clearInterval(polling)
    }
  }, [activeId, projectId, refreshHistory, showError])

  const update = (next: Workflow) => {
    if (!workflow) return
    setEvidenceStep(undefined)
    setPast(current => [...current.slice(-49), workflow])
    setFuture([])
    setWorkflow(next)
    setIssues([])
    setMessage('')
  }

  const save = useCallback(async (next: Workflow | undefined = workflow, announce = true) => {
    if (!project || !next) return undefined
    setIssues([])
    setMessage('')
    if (next === project.workflow) return project
    const saved = await api<Project>(`/projects/${project.id}/workflow`,
      {expected_revision: project.revision, workflow: next}, 'PUT')
    setProject(saved)
    setWorkflow(current => current === next ? saved.workflow : current)
    setProjects(current => current.map(item => item.id === saved.id ? saved : item))
    if (announce) setMessage('Workflow saved.')
    return saved
  }, [project, workflow])

  useEffect(() => {
    const listener = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault()
        if (!busy && dirty) void save().catch(showError)
      }
    }
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [busy, dirty, save, showError])

  const action = async (operation: () => Promise<unknown>) => {
    setBusy(true)
    setMessage('')
    setIssues([])
    try {
      await operation()
    } catch (error) {
      showError(error)
    } finally {
      setBusy(false)
    }
  }
  const leave = () => !dirty || window.confirm('Leave this workflow and discard unsaved changes?')
  const goToProjects = () => {
    if (!leave()) return
    setProject(undefined)
    setWorkflow(undefined)
    setRun(null)
    setIssues([])
    setMessage('')
    localStorage.removeItem('openbench-project')
  }
  const create = (starter?: string) => {
    if (leave()) void action(async () => {
      await openProject(await api<Project>('/projects', starter ? {template: starter} : {}))
      if (!starter) setView('Workflow')
    })
  }
  const openRun = (id: string, owner: string) => {
    void action(async () => {
      setEvents([])
      setEvidenceStep(undefined)
      setRun(await api<Run>(`/runs/${id}`))
      localStorage.setItem(`openbench-run-${owner}`, id)
    })
  }
  const startRun = (debug = false) => {
    if (!project || !workflow || !workflow.steps.length) return
    void action(async () => {
      const saved = dirty ? await save(workflow, false) : project
      if (!saved) return
      const result = await api<Run>(`/projects/${saved.id}/runs`, {
        snapshot_hash: saved.hash, idempotency_key: crypto.randomUUID(), mode: 'simulation', seed: 42, debug,
      })
      setEvents([])
      setEvidenceStep(undefined)
      setRun(result)
      localStorage.setItem(`openbench-run-${saved.id}`, result.id)
      if (view === 'History') setView('Run')
    })
  }

  const move = (source: number, destination: number) => {
    if (!workflow || source === destination || destination < 0 || destination >= workflow.steps.length) return
    const steps = [...workflow.steps]
    steps.splice(destination, 0, steps.splice(source, 1)[0])
    update({...workflow, steps})
    setSelected(destination)
  }
  const add = (type: StepType) => {
    if (!workflow || workflow.steps.length >= 100) return
    const index = insertion ?? workflow.steps.length
    const step = makeStep(workflow, type, index)
    const steps = workflow.steps.toSpliced(index, 0, step)
    const resources = type === 'measure' && !Object.keys(workflow.resources ?? {}).length
      ? {meter: {adapter: 'simulated-meter' as const, fixture: 'voltage-normal-v1'}} : workflow.resources
    update({...workflow, steps, resources})
    setSelected(index)
    setEvidenceStep(undefined)
    setInsertion(null)
    setView('Workflow')
    setInspect('Inspector')
  }
  const saveBlocks = (next: Block[]) => {
    localStorage.setItem('openbench-blocks', JSON.stringify(next))
    setBlocks(next)
  }
  const latest = run?.verdict ? run.steps : events.flatMap(event => event.type === 'step_finished' ? [event.payload] : [])
  const running = activeId ? events.findLast(event => event.type === 'step_started')?.payload.step_id : undefined
  const actualResult = latest.find(step => step.step_id === currentStep?.id)
  const storedStep = latest.find(step => step.step_id === evidenceStep)
  const inspectResult = (id: string) => {
    const index = workflow?.steps.findIndex(step => step.id === id) ?? -1
    if (index >= 0) setSelected(index)
    setEvidenceStep(id)
    setInspect('Inspector')
  }

  const runControl = workflow && (activeId
    ? <button className="stop" disabled={busy} onClick={() => void action(() => api(`/runs/${activeId}/cancel`, {}))}>
      <span aria-hidden="true">■</span> Stop</button>
    : <button className="primary" disabled={busy || validationPending || !workflow.steps.length || !!issues.length} onClick={() => startRun()}>
      <span aria-hidden="true">▶</span> {replayDraft && guided ? 'Run CSV replay' : 'Run Simulation'}</button>)
  const openView = (next: View) => {
    setView(next)
    setEvidenceStep(undefined)
    if (next === 'History' && project) void refreshHistory(project.id).catch(showError)
  }

  const inlineBlocks = view === 'Workflow' && format === 'Blocks'
  const stepSettings = project && workflow && currentStep && <StepInspector
    inline={inlineBlocks} projectId={project.id} step={currentStep} index={selected} workflow={workflow} result={actualResult}
    issues={issues.filter(issue => issue.field_path.startsWith(`steps.${selected}.`))}
    update={step => update({...workflow, steps: workflow.steps.with(selected, step)})}
    updateParameter={(name, value) => {
      const params = workflow.parameters ?? {}
      update({...workflow, parameters: {...params, [name]: {...params[name], default: value}}})
    }}
    remove={() => {
      update({...workflow, steps: workflow.steps.toSpliced(selected, 1)})
      setSelected(Math.max(0, selected - 1))
    }} />

  const templateCards = <div className="templates">
    {templates.map((starter, index) => <button className="template" disabled={busy} key={starter.id} onClick={() => create(starter.id)}>
      <span className="template-icon" aria-hidden="true">{['∿', '▤', 'Ω'][index]}</span>
      <strong>{starter.name}</strong><span>{starter.description}</span><span className="template-action">Open example <b aria-hidden="true">↗</b></span>
    </button>)}
  </div>

  return <div className="app">
    <a className="skip" href="#main">Skip to workspace</a>
    <header className="topbar">
      <button className="brand" onClick={goToProjects}><span className="brand-icon" aria-hidden="true">∿</span>OpenBench</button>
      {project && <nav className="mode-nav" aria-label="Workbench views">
        <button aria-current={view === 'Run' ? 'page' : undefined} onClick={() => openView('Run')}>Run</button>
        <button aria-current={view === 'History' ? 'page' : undefined} onClick={() => openView('History')}>History</button>
        <button aria-current={!guided ? 'page' : undefined} onClick={() => {setFormat('Blocks'); openView('Workflow')}}>Edit workflow</button>
      </nav>}
      <div className="project-state">{project && !guided && <><strong>{workflow?.name}</strong>
        <span className="saved">{dirty ? 'Unsaved changes' : `Saved · R${project.revision}`}</span></>}</div>
      <div className="toolbar">
        {project && workflow && !guided && <>
          <button disabled={busy || !dirty} onClick={() => void action(() => save())}>Save</button>
          <button disabled={busy} onClick={() => void action(async () => {
            const result = await api<{warnings: Issue[]}>('/workflows/validate', {workflow})
            setMessage(result.warnings[0]?.message ?? 'Workflow is valid.')
          })}>Validate</button>
          {!activeId && view === 'Workflow' && <button disabled={busy || validationPending || !workflow.steps.length || !!issues.length}
            onClick={() => startRun(true)}>Debug blocks</button>}
          {runControl}
        </>}
        <button aria-expanded={help} onClick={() => setHelp(!help)}>Help</button>
      </div>
    </header>
    {activeId && run && <DebugPause run={run} events={events} onError={showError} />}

    <div className="modebar"><span aria-hidden="true">◉</span> {usesCsv
      ? mixed ? 'Simulation and CSV replay · local data' : 'CSV replay · local data'
      : 'Simulation — synthetic readings, no physical device'}
      {project && !guided && <span className="local-label">Local workspace</span>}</div>
    {(message || help || importFile) && <div className="messages">
      {message && <pre className={`notice ${issues.length ? 'error' : ''}`} role={issues.length ? 'alert' : 'status'}>{message}</pre>}
      {help && <div className="notice"><strong>Working in OpenBench</strong>
        <p>Open an example and run it to see readings. Use Edit workflow to change steps or resources. Save with Ctrl/Cmd+S.</p>
        <Field label="Appearance"><select value={theme} onChange={event => setTheme(event.target.value)}>
          <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
        </select></Field></div>}
      {importFile && <div className="notice" role="status">
        <p>Import <strong>{importFile.name}</strong> as a new project?</p>
        <button onClick={() => {
          void action(async () => {
            if (importFile.size > 131072) throw new Error('Choose a YAML project of 128 KiB or less.')
            await openProject(await api<Project>('/projects/import', {yaml: await importFile.text()}))
            setImportFile(undefined)
          })
        }}>Confirm import</button> <button onClick={() => setImportFile(undefined)}>Cancel import</button>
      </div>}
    </div>}
    <input hidden ref={file} type="file" accept=".yaml,.yml,application/yaml" aria-label="Select a project YAML file"
      onChange={event => {setImportFile(event.target.files?.[0]); event.target.value = ''}} />
    {!project || !workflow ? <main className="welcome" id="main" tabIndex={-1}>
      <div className="welcome-heading">
        <h1>Start a measurement</h1><p>Run an example, check a numeric column from your CSV, or open a saved workflow.</p>
        <div className="featured-example">
          <span className="template-icon" aria-hidden="true">∿</span>
          <div><h2>Voltage stability</h2><p>Collect five readings and check the average against a voltage range.</p>
            <div className="example-path" aria-hidden="true"><b>Meter</b> → <b>Average</b> → <b>Pass limits</b></div></div>
          <button className="primary" disabled={busy || !templates.length} onClick={() => create('voltage-stability')}>Start with example</button>
        </div>
        <div className="inline"><button disabled={busy || loading} aria-expanded={csvSetup} onClick={() => setCsvSetup(!csvSetup)}>Use my CSV</button>
          <button disabled={busy || loading} onClick={() => create()}>Blank workflow</button>
          <button disabled={busy || loading} onClick={() => file.current?.click()}>Import project</button></div>
      </div>
      {csvSetup && <CsvMeasurement busy={busy} cancel={() => setCsvSetup(false)}
        create={draft => void action(async () => openProject(await api<Project>('/projects', {workflow: draft})))} />}
      {loading && <p role="status">Loading workspace…</p>}
      {!!templates.length && <details className="more-templates"><summary>More examples</summary>{templateCards}</details>}
      {!!projects.length && <section><h2>Recent projects</h2><div className="recent">
        {projects.map(item => <button key={item.id} onClick={() => void action(async () =>
          openProject(await api<Project>(`/projects/${item.id}/workflow`)))}>{item.name}<span className="mono">R{item.revision}</span></button>)}
      </div></section>}
    </main> : guided ? <main id="main" tabIndex={-1} className="guided-workspace">
      <div className="guided-heading">
        <div><button className="subtle back-projects" onClick={goToProjects}>← Projects</button>
          <h1>{workflow.name}</h1>
          {view === 'Run' && workflow.description && !workflow.steps.some(step => step.enabled !== false && step.type === 'import_csv') &&
            <p className="muted">{workflow.description}</p>}
        </div>
        <div className="guided-controls">{runControl}
          {dirty && <span className="small">Unsaved changes</span>}</div>
      </div>
      {view === 'History' ? <div className="guided-history">
        <History key={project.id} rows={history} projectId={project.id} currentRun={run}
          onOpen={id => {openRun(id, project.id); setView('Run')}} showError={showError} />
      </div> : <GuidedRun key={project.id} projectId={project.id} workflow={workflow} run={run} events={events} update={update} edit={() => {setFormat('Flow'); openView('Workflow')}} />}
    </main> : <div className={inlineBlocks ? "workbench block-workbench" : "workbench"}>
      <aside className="sidebar" aria-label="Project and steps">
        <div className="sidebar-block"><h2>Workspace</h2>
          <Field label="Open project"><select disabled={busy} value={project.id} onChange={event => {
            const id = event.target.value
            if (leave()) void action(async () => openProject(await api<Project>(`/projects/${id}/workflow`)))
          }}>{projects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></Field>
          <nav aria-label="Project views">
            {(['Workflow', 'Resources', 'Templates'] as View[]).map((name, index) =>
              <button key={name} aria-current={view === name ? 'page' : undefined} onClick={() => {
                openView(name)
              }}><span aria-hidden="true">{['≡', '◇', '▤'][index]}</span>{name}</button>)}
          </nav>
        </div>
        <div className="sidebar-block palette"><h2>Step palette</h2>
          <Field label="Search steps"><input type="search" placeholder="Find a step…" value={search}
            onChange={event => setSearch(event.target.value)} /></Field>
          {Object.entries(catalog).filter(([, item]) => item.label.toLowerCase().includes(search.trim().toLowerCase()))
            .map(([key, item]) => <button key={key} className="palette-button" disabled={workflow.steps.length >= 100}
              onClick={() => add(key as StepType)}><span className="palette-icon" aria-hidden="true">{item.icon}</span>{item.label}
              <span className="plus" aria-hidden="true">+</span></button>)}
          {!Object.values(catalog).some(item => item.label.toLowerCase().includes(search.trim().toLowerCase())) && <p>No matching steps.</p>}
        </div>
        <div className="sidebar-block">
          <RepeatGroup key={project.id} workflow={workflow} update={update} />
          {run?.verdict && <label><input type="checkbox" checked={compareRun} onChange={e => setCompareRun(e.target.checked)} /> Compare against selected run snapshot</label>}
          <WorkflowChanges key={compareRun && run?.verdict ? run.id : project.id + project.revision} workflow={workflow}
            saved={compareRun && run?.verdict ? run.workflow : project.workflow} update={update} />
          <ProcedureLibrary key={project.id + '-procedures'} workflow={workflow} index={insertion ?? workflow.steps.length}
            insert={(next, index) => {
              update(next); setSelected(index); setInsertion(null); setView('Workflow'); setEvidenceStep(undefined); setInspect('Inspector')
            }} />
          <details><summary>Reusable blocks</summary>
            <Field label="Block name"><input maxLength={80} value={blockName} onChange={event => setBlockName(event.target.value)} /></Field>
            <div className="split">
              <Field label="First step"><input type="number" min={1} max={workflow.steps.length} value={blockFirst}
                onChange={event => setBlockFirst(event.target.valueAsNumber || 0)} /></Field>
              <Field label="Last step"><input type="number" min={1} max={workflow.steps.length} value={blockLast}
                onChange={event => setBlockLast(event.target.valueAsNumber || 0)} /></Field>
            </div>
            <button disabled={!blockName.trim() || blockFirst < 1 || blockLast < blockFirst || blockLast > workflow.steps.length}
              onClick={() => {
                try {
                  saveBlocks([...blocks, captureBlock(workflow, blockName, blockFirst - 1, blockLast - 1)])
                  setBlockNotice('Block saved in this browser.')
                  setBlockName('')
                } catch (error) { setBlockNotice(String(error instanceof Error ? error.message : error)) }
              }}>Save block</button>
            {blocks.map(block => <div key={block.id} className="configuration">
              <strong>{block.name}</strong>
              <button aria-label={`Insert ${block.name}`} onClick={() => {
                try {
                  const index = insertion ?? workflow.steps.length
                  update(insertBlock(workflow, block, index))
                  setSelected(index)
                  setInsertion(null)
                  setView('Workflow')
                  setBlockNotice('Block inserted.')
                } catch (error) { setBlockNotice(String(error instanceof Error ? error.message : error)) }
              }}>Insert</button>
              <button className="subtle" aria-label={`Remove saved block ${block.name}`} onClick={() => {
                try { saveBlocks(blocks.filter(item => item.id !== block.id)); setBlockNotice('Block removed.') }
                catch (error) { setBlockNotice(String(error instanceof Error ? error.message : error)) }
              }}>Remove saved block</button>
            </div>)}
            {blockNotice && <p role="status" className="small">{blockNotice}</p>}
          </details>
        </div>
        <div className="sidebar-block sidebar-actions">
          <button disabled={busy} onClick={() => create()}>Blank workflow</button><button disabled={busy} onClick={() => {if (leave()) file.current?.click()}}>Import project</button>
          <a href={`/api/projects/${project.id}/workflow.yaml`} download="workflow.yaml">Download saved YAML ↗</a>
          <a href={`/api/projects/${project.id}/operator-source.zip`} download="operator-source.zip">Download saved workflow with CSV files</a>
        </div>
      </aside>
      <main className="main" id="main" tabIndex={-1}>
        {view === 'Workflow' && <>
          <div className="editor-heading">
            <div><p className="workspace-caption">WORKFLOW</p>
              <h1>{workflow.name || 'Untitled workflow'}</h1><p className="muted">{workflow.description}</p></div>
            <div className="segmented" aria-label="Workflow presentation">
              {(['Blocks', 'Flow'] as const).map(name => <button key={name} aria-pressed={format === name}
                onClick={() => setFormat(name)}>{name}</button>)}</div>
          </div>
          <div className="sequence-bar"><span>{workflow.steps.length} {workflow.steps.length === 1 ? 'block' : 'blocks'}</span>
            <div className="inline">
              <button className="subtle" disabled={!past.length} onClick={() => {
                setFuture([workflow, ...future]); setWorkflow(past.at(-1)); setPast(past.slice(0, -1)); setIssues([]); setMessage('')
              }}>Undo</button>
              <button className="subtle" disabled={!future.length} onClick={() => {
                setPast([...past, workflow]); setWorkflow(future[0]); setFuture(future.slice(1)); setIssues([]); setMessage('')
              }}>Redo</button>
            </div>
          </div>
          {!workflow.steps.length && <div className="empty-sequence"><h2>Add your first block</h2>
            <p>Start with meter readings or measurements from a file.</p><div className="inline">
              <button onClick={() => add('measure')}>Measure with simulator</button>
              <button onClick={() => add('import_csv')}>Start from CSV</button></div></div>}
          {format === 'Flow' ? <FlowView workflow={workflow} selected={selected} update={update} select={index => {setSelected(index); setEvidenceStep(undefined); setInspect('Inspector')}} /> :
            <ol className="sequence">
              {workflow.steps.map((step, index) => {
                const result = latest.find(item => item.step_id === step.id)
                const invalid = issues.some(item => item.field_path.startsWith(`steps.${index}.`))
                return <li key={index}
                  onDragStart={event => {drag.current = index; event.dataTransfer.setData('text/plain', String(index))}}
                  onDragEnd={() => {drag.current = null}} onDragOver={event => event.preventDefault()}
                  onDrop={event => {event.preventDefault(); if (drag.current !== null) move(drag.current, index); drag.current = null}}>
                  <div draggable className={`step-card ${index === selected ? 'selected' : ''} ${step.id === running ? 'running' : ''}`}>
                    <button className="step-select" onClick={() => {setSelected(index); setEvidenceStep(undefined); setInspect('Inspector')}} aria-pressed={index === selected} aria-expanded={index === selected && !storedStep && inspect === 'Inspector'}>
                      <span className="step-number">{String(index + 1).padStart(2, '0')}</span>
                      <span className="step-icon" aria-hidden="true">{catalog[step.type].icon}</span>
                      <span className="step-detail"><strong>{step.label || catalog[step.type].label}</strong>
                        <span className="small mono">{stepSummary(step)}</span>
                        {step.when && <span className="small">If {step.when.check} {step.when.status === 'PASS' ? 'passes' : 'fails'}</span>}</span>
                    </button>
                    {invalid && <span className="field-error small">Invalid</span>}
                    {step.id === running && !result && <VerdictBadge value={null} />}
                    {result && <span className="inline step-result"><span className="small mono">{result.duration_ms} ms</span><VerdictBadge value={result.status} /></span>}
                    <button className="reorder" aria-label={`Move ${step.id} up`} disabled={!index} onClick={() => move(index, index - 1)}>↑</button>
                    <button className="reorder" aria-label={`Move ${step.id} down`} disabled={index === workflow.steps.length - 1}
                      onClick={() => move(index, index + 1)}>↓</button>
                  </div>
                  {index === selected && !storedStep && inspect === 'Inspector' && <div className="block-settings"
                    role="group" aria-label={`Settings for ${step.label || catalog[step.type].label}`}>
                    {stepSettings}
                    <button className="block-done" onClick={event => {
                      event.currentTarget.closest('li')?.querySelector<HTMLButtonElement>('.step-select')?.focus()
                      setSelected(-1)
                    }}>Done</button>
                  </div>}
                  <button className="insert" aria-label={`Add block after ${step.id}`} aria-expanded={insertion === index + 1}
                    onClick={() => setInsertion(insertion === index + 1 ? null : index + 1)}>+ Add block</button>
                  {insertion === index + 1 && <div className="inline insertion">
                    {Object.entries(catalog).map(([key, item]) => <button key={key} disabled={workflow.steps.length >= 100}
                      onClick={() => add(key as StepType)}>{item.label}</button>)}
                  </div>}
                </li>
              })}
            </ol>}
        </>}
        {view === 'Resources' && <ResourceEditor workflow={workflow} update={update} fixtures={fixtures} />}
        {view === 'Templates' && <section className="config-content"><h2>Templates</h2>{templateCards}</section>}
        <RunConsole run={run} events={events} onInspect={inspectResult} />
      </main>
      <aside className="inspector" aria-label="Step inspector and copilot">
        <div className="inspector-tabs" aria-label="Inspector view">
          {(['Inspector', 'Copilot'] as const).map(name => <button key={name} aria-pressed={inspect === name}
            onClick={() => setInspect(name)}>{inlineBlocks && name === 'Inspector' ? 'Project' : name}</button>)}
        </div>
        <div className="inspector-body">
          {inspect === 'Copilot' ? <Copilot key={project.id} workflow={workflow} run={run} apply={next => {
            update(next); setView('Workflow'); void save(next).catch(showError)
          }} /> : <>
            {storedStep ? <div className="inspection-result">
              <h2>Stored step · {storedStep.step_id}</h2>
              <p className="small mono">Revision {run?.workflow_sha256.slice(0, 8)} · Simulation</p>
              <p><VerdictBadge value={storedStep.status} /> <span className="mono">{storedStep.duration_ms} ms</span></p>
              {storedStep.output !== undefined && <p className="mono">{JSON.stringify(storedStep.output)} {storedStep.unit}</p>}
              {storedStep.limit && <p>{storedStep.limit.lower}–{storedStep.limit.upper} {storedStep.unit}
                {' · '}{storedStep.limit.inclusive ? 'inclusive' : 'exclusive'}</p>}
              {storedStep.message && <p>{storedStep.message}</p>}
              <button onClick={() => {setView('Workflow'); setEvidenceStep(undefined)}}>Back to editor</button>
            </div> : inlineBlocks ? null : currentStep ? stepSettings
              : <p className="muted">Select a step to edit its settings.</p>}
            <hr /><details><summary>Workflow details</summary>
              <Field label="Workflow name"><input value={workflow.name} onChange={event => update({...workflow, name: event.target.value})} /></Field>
              <Field label="Description"><textarea value={workflow.description ?? ''}
                onChange={event => update({...workflow, description: event.target.value})} /></Field>
            </details>
          </>}
        </div>
      </aside>
    </div>}
    <footer><span>OpenBench · v0.2.0</span></footer>
  </div>
}

createRoot(document.getElementById('root')!).render(<App />)
