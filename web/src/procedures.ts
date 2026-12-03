import { insertBlock } from './blocks'
import type { Block } from './blocks'
import { quantities } from './model'
import type { Step, Unit, Workflow } from './model'

export type Port = {ref: string; name: string}
type Input = Port & {unit?: Unit}
export type Procedure = Pick<Block, 'steps' | 'resources' | 'parameters'> & {name: string; inputs: Input[]; outputs: Port[]}
export type Library = {format: 'openbench-procedures'; version: 1; procedures: Procedure[]}
export const asLibrary = (procedures: Procedure[]): Library => ({format: 'openbench-procedures', version: 1, procedures})

export function signals(steps: Step[]) {
  const ports = new Map<string, Unit | undefined>()
  for (const step of steps) {
    if (step.enabled === false) continue
    if (step.type === 'measure') {
      ports.set(step.id + '.samples', quantities[step.args.quantity])
      if (step.args.until) ports.set(step.id + '.status', undefined)
    } else if (step.type === 'import_csv') ports.set(step.id + '.samples', step.args.unit)
    else if ('input' in step.args && step.type !== 'assert_range') ports.set(step.id + '.value', ports.get(step.args.input.ref))
    else if (step.type === 'assert_range') ports.set(step.id + '.status', undefined)
  }
  return ports
}

function dependencies(step: Step) {
  const ref = 'input' in step.args ? step.args.input.ref : 'source' in step.args ? step.args.source.ref : undefined
  return [...(ref ? [ref] : []), ...(step.when ? [step.when.check + '.status'] : [])]
}

export function captureProcedure(workflow: Workflow, first: number, last: number, name: string): Procedure {
  if (!Number.isInteger(first) || !Number.isInteger(last) || first < 0 || last >= workflow.steps.length || first > last)
    throw new Error('Choose a range of whole step numbers within this workflow.')
  const steps = structuredClone(workflow.steps.slice(first, last + 1))
  const ids = new Set(steps.map(step => step.id))
  const preceding = signals(workflow.steps.slice(0, first))
  const inputs = [...new Set(steps.flatMap(dependencies))].filter(ref => !ids.has(ref.split('.')[0])).map(ref => {
    if (!preceding.has(ref)) throw new Error('An input needs an earlier enabled source: ' + ref)
    return {ref, name: ref, unit: preceding.get(ref)}
  })
  const outputs = [...signals(workflow.steps.slice(0, last + 1)).keys()].filter(ref => ids.has(ref.split('.')[0]))
    .map(ref => ({name: ref, ref}))
  const resources: Procedure['resources'] = {}
  const parameters: Procedure['parameters'] = {}
  for (const step of steps) {
    if (step.type === 'measure' && workflow.resources?.[step.resource]) resources[step.resource] = workflow.resources[step.resource]
    if (step.type === 'assert_range') for (const limit of [step.args.lower, step.args.upper]) {
      if ('param' in limit && workflow.parameters?.[limit.param]) parameters[limit.param] = workflow.parameters[limit.param]
    }
  }
  return {name, steps, inputs, outputs, resources, parameters}
}

export function compatible(port: Input, available: Map<string, Unit | undefined>) {
  const suffix = port.ref.slice(port.ref.lastIndexOf('.'))
  return [...available].filter(([ref, unit]) => ref.endsWith(suffix) && unit === port.unit).map(([ref]) => ref)
}

export function applyProcedure(workflow: Workflow, procedure: Procedure, index: number, bindings: Record<string, string>) {
  if (!Number.isInteger(index) || index < 0 || index > workflow.steps.length) throw new Error('Choose a valid insertion point.')
  const available = signals(workflow.steps.slice(0, index))
  const byRef = new Map<string, string>()
  for (const port of procedure.inputs) {
    const binding = bindings[port.name]
    if (!compatible(port, available).includes(binding)) throw new Error('Choose a compatible source for ' + port.name + '.')
    byRef.set(port.ref, binding)
  }
  const next = insertBlock(workflow, procedure, index)
  const ids = new Map<string, string>()
  procedure.steps.forEach((original, offset) => {
    const copy = next.steps[index + offset]
    ids.set(original.id, copy.id)
    if ('input' in original.args && 'input' in copy.args) {
      copy.args.input.ref = byRef.get(original.args.input.ref) ?? copy.args.input.ref
    }
    if ('source' in original.args && 'source' in copy.args) {
      copy.args.source.ref = byRef.get(original.args.source.ref) ?? copy.args.source.ref
    }
    if (original.when && copy.when) {
      const mapped = byRef.get(original.when.check + '.status')
      if (mapped) copy.when.check = mapped.split('.')[0]
    }
  })
  const outputs = procedure.outputs.map(port => {
    const [id, suffix] = port.ref.split('.')
    return {name: port.name, ref: ids.get(id) + '.' + suffix}
  })
  return {workflow: next, outputs}
}
