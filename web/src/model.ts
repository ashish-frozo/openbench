export type Unit = 'V' | 'A' | 'ohm' | 'degC' | 'Hz' | 'ms' | 'dimensionless'
export const units: Unit[] = ['V', 'A', 'ohm', 'degC', 'Hz', 'ms', 'dimensionless']
export type Quantity = 'voltage_dc' | 'current_dc' | 'resistance' | 'temperature' | 'frequency'
export const quantities: Record<Quantity, Unit> = {
  voltage_dc: 'V', current_dc: 'A', resistance: 'ohm', temperature: 'degC', frequency: 'Hz',
}
export type Ref = { ref: string }
export type Limit = { param: string } | { value: number; unit: Unit }
export const operations = {
  mean: 'Average', min: 'Minimum', max: 'Maximum', median: 'Median', stddev: 'Standard deviation',
  interpolate: 'Interpolate or extrapolate', moving_average: 'Trailing moving average',
  first_order_lowpass: 'First-order low-pass filter', solve_2x2: 'Solve two linear equations',
  pid: 'PID calculation', fuzzy: 'Three-rule fuzzy controller',
  rms: 'Root mean square', fft_peak_amplitude: 'FFT peak amplitude', fit_intercept: 'Linear fit intercept',
}
export type Operation = keyof typeof operations
export const statisticSettings: Partial<Record<Operation, Record<string, [string, number]>>> = {
  interpolate: {index: ['Sample index', 0]},
  moving_average: {window: ['Window in samples', 3]},
  first_order_lowpass: {interval_s: ['Sample interval (s)', 1], time_constant_s: ['Time constant (s)', 1]},
  pid: {interval_s: ['Sample interval (s)', 1], setpoint: ['Setpoint', 0], kp: ['Proportional gain', 1],
    ki: ['Integral gain', 0], kd: ['Derivative gain', 0]},
  fuzzy: {setpoint: ['Setpoint', 0], error_span: ['Error span', 1], output_span: ['Output span', 1]},
  solve_2x2: {a11: ['A₁₁', 1], a12: ['A₁₂', 0], a21: ['A₂₁', 0], a22: ['A₂₂', 1],
    component: ['Solution component (1 or 2)', 1]},
}
export type Args = {
  measure: { quantity: Quantity; count: number; interval_ms: number; until?: {lower: number; upper: number} }
  import_csv: { source_name?: string; file: string; column: string; unit: Unit }
  aggregate: { operation: Operation; input: Ref } & Partial<Record<
    'index' | 'window' | 'interval_s' | 'time_constant_s' | 'setpoint' | 'kp' | 'ki' | 'kd' |
    'error_span' | 'output_span' | 'a11' | 'a12' | 'a21' | 'a22' | 'component', number>>
  scale_offset: { input: Ref; scale: number; offset: {value: number; unit: Unit} }
  assert_range: { input: Ref; lower: Limit; upper: Limit; inclusive: boolean }
  wait: { duration_ms: number }
  note: { text: string }
  annotate: { source: Ref; label: string }
  report: { title?: string }
}
export type StepType = keyof Args
export type Step = {
  [K in StepType]: {id: string; label?: string; enabled?: boolean; when?: {check: string; status: 'PASS' | 'FAIL'}; timeout_ms?: number; type: K; args: Args[K]}
  & (K extends 'measure' ? { resource: string } : {})
}[StepType]
export type Resource = { adapter: 'simulated-meter'; fixture: string }
export type Parameter = { type: 'number'; unit: Unit; default: number }
export type Workflow = {
  schema_version: '1.0'; id: string; name: string; description?: string; metadata?: Record<string, string>; mode?: 'simulation'
  resources?: Record<string, Resource>; parameters?: Record<string, Parameter>; steps: Step[]
}
export type ProjectItem = { id: string; name: string; revision: number }
export type Project = ProjectItem & { hash: string; workflow: Workflow }
export type Template = { id: string; name: string; description: string }
export type Fixture = { id: string; unit: Unit; mode: string; error?: string }
export type Issue = { field_path: string; code: string; message: string }
export type Verdict = 'PASS' | 'FAIL' | 'ERROR' | 'CANCELED' | 'SKIPPED'
export type Sample = { step_id: string; index: number; value: number; unit: Unit; relative_ms: number }
export type StepResult = {
  step_id: string; type: StepType; status: Verdict; output?: unknown; unit?: Unit
  message?: string; reason_code?: string; duration_ms: number
  limit?: { lower: number; upper: number; inclusive: boolean }
}
export type RunEvent = {
  seq: number; timestamp: string; relative_ms: number; run_id: string
} & (
  { type: 'sample'; payload: Sample } | { type: 'step_finished'; payload: StepResult }
  | { type: 'step_started'; payload: { step_id: string } }
  | { type: 'debug_paused'; payload: { step_id: string; ticket: number } }
  | { type: 'diagnostic'; payload: { message: string } }
  | { type: 'run_created' | 'run_validating' | 'run_queued' | 'run_started' | 'run_finished'; payload: object }
)
export type RunRow = {
  id: string; state: string; verdict: Verdict | null; created_at: string; mode: string
  duration_ms?: number; workflow_sha256: string
}
export type Run = RunRow & {
  events: RunEvent[]; samples: Sample[]; steps: StepResult[]
  workflow: Workflow; message?: string; artifacts?: Record<string, unknown>
}
export type Draft = { provider: string; workflow: Workflow; warnings: string[] }
export type Comparison = {
  comparable: boolean; baseline_verdict: Verdict; candidate_verdict: Verdict
  changes: { field: string; baseline: unknown; candidate: unknown }[]
  steps: {
    step_id: string; baseline: unknown; candidate: unknown; unit?: Unit
    baseline_status?: Verdict; candidate_status?: Verdict; absolute_delta: number | null
    relative_delta: number | null; baseline_limit: unknown; candidate_limit: unknown
  }[]
}
export const catalog: Record<StepType, { label: string; icon: string }> = {
  measure: { label: 'Measure', icon: '∿' }, import_csv: { label: 'Import CSV', icon: '▤' },
  aggregate: { label: 'Calculate statistic', icon: '∑' }, assert_range: { label: 'Check limits', icon: '✓' },
  scale_offset: {label: 'Scale and offset', icon: '×'},
  wait: { label: 'Wait', icon: '◷' }, note: { label: 'Note', icon: '≡' },
  annotate: { label: 'Annotate', icon: '⊞' }, report: { label: 'Report', icon: '▧' },
}
export const terminal = (run: RunRow | null) => !!run?.verdict

export class ApiError extends Error {
  constructor(readonly issues: Issue[]) {
    super(issues.map(item => [item.field_path, item.message].filter(Boolean).join(' · ')).join('\n'))
  }
}

export async function api<T>(route: string, body?: unknown, method = 'POST'): Promise<T> {
  const response = await fetch('/api' + route, body === undefined ? {} : {
    method, headers: { 'Content-Type': 'application/json', 'X-OpenBench': 'workspace' }, body: JSON.stringify(body),
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}))
    throw new ApiError(detail.errors ?? [detail.error ?? { field_path: '', message: 'The local service is unavailable.' }])
  }
  return response.json() as Promise<T>
}

export function text(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'number') return String(Number(value.toPrecision(10)))
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

export function stepSummary(step: Step): string {
  switch (step.type) {
    case 'measure': return step.args.until
      ? `Up to ${step.args.count} readings · stop at ${step.args.until.lower} to ${step.args.until.upper} ${quantities[step.args.quantity]}`
      : `${step.args.count} readings · ${step.args.interval_ms} ms interval · ${step.resource || 'select resource'}`
    case 'import_csv': return `${step.args.file} · ${step.args.column} (${step.args.unit})`
    case 'aggregate': return `${step.args.operation} · ${step.args.input.ref}`
    case 'scale_offset': return `${step.args.input.ref} × ${step.args.scale} + ${step.args.offset.value} ${step.args.offset.unit}`
    case 'assert_range': {
      const label = (limit: Limit) => 'param' in limit ? limit.param : `${limit.value} ${limit.unit}`
      return `${label(step.args.lower)} to ${label(step.args.upper)} · ${step.args.inclusive ? 'inclusive' : 'exclusive'}`
    }
    case 'wait': return `${step.args.duration_ms} ms`
    case 'note': return step.args.text
    case 'annotate': return step.args.label || step.args.source.ref
    case 'report': return step.args.title || 'Generate run evidence'
  }
}

export function makeStep(workflow: Workflow, type: StepType, index: number): Step {
  const existing = new Set(workflow.steps.map(step => step.id))
  let count = 1
  while (existing.has(`${type}-${count}`)) count++
  const id = `${type}-${count}`
  const earlier = workflow.steps.slice(0, index).filter(step => step.enabled !== false)
  const samples = earlier.findLast(step => step.type === 'measure' || step.type === 'import_csv')
  const value = earlier.findLast(step => step.type === 'aggregate' || step.type === 'scale_offset')
  const input = { ref: samples ? `${samples.id}.samples` : '' }
  const source = value?.type === 'aggregate' ? earlier.find(step => step.id === value.args.input.ref.split('.')[0]) : samples
  const measuredUnit = value?.type === 'scale_offset' ? value.args.offset.unit : source?.type === 'measure'
    ? quantities[source.args.quantity] : source?.type === 'import_csv' ? source.args.unit : 'V'
  switch (type) {
    case 'measure': return { id, type, resource: Object.keys(workflow.resources ?? {})[0] ?? 'meter',
      args: {quantity: 'voltage_dc', count: 5, interval_ms: 100} }
    case 'import_csv': return { id, type, args: {file: 'temperature.csv', column: 'temperature', unit: 'degC'} }
    case 'aggregate': return { id, type, args: { operation: 'mean', input } }
    case 'scale_offset': return {id, type, args: {input: {ref: value ? `${value.id}.value` : ''},
      scale: 1, offset: {value: 0, unit: measuredUnit}}}
    case 'assert_range': return { id, type, args: {
      input: {ref: value ? `${value.id}.value` : ''}, lower: {value: 0, unit: measuredUnit},
      upper: {value: 5, unit: measuredUnit}, inclusive: true,
    } }
    case 'wait': return { id, type, args: { duration_ms: 1000 } }
    case 'note': return { id, type, args: { text: '' } }
    case 'annotate': return { id, type, args: { source: value ? { ref: `${value.id}.value` } : input, label: '' } }
    case 'report': return { id, type, args: {} }
  }
}
