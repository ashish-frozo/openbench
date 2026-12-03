import type { Ref, Step, Workflow } from './model'

export type Block = {
  id: string
  name: string
  steps: Step[]
  resources: NonNullable<Workflow['resources']>
  parameters: NonNullable<Workflow['parameters']>
}

export function captureBlock(workflow: Workflow, name: string, start: number, end: number): Block {
  const steps = workflow.steps.slice(start, end + 1)
  if (!name.trim() || !steps.length) throw new Error('Enter a block name and choose a range of steps.')
  const resources: Block['resources'] = {}
  const parameters: Block['parameters'] = {}
  const earlier = new Set<string>()
  for (const step of steps) {
    if (step.when && !earlier.has(step.when.check))
      throw new Error(`Include the earlier check used by ${step.id} (${step.when.check}).`)
    const reference = 'input' in step.args ? step.args.input : 'source' in step.args ? step.args.source : null
    if (reference && !earlier.has(reference.ref.split('.')[0]))
      throw new Error(`Include the earlier step used by ${step.id} (${reference.ref}).`)
    if (step.type === 'measure') {
      if (!Object.hasOwn(workflow.resources ?? {}, step.resource))
        throw new Error(`Bind the simulator resource used by ${step.id} before saving this block.`)
      resources[step.resource] = workflow.resources![step.resource]
    }
    if (step.type === 'assert_range') {
      for (const limit of [step.args.lower, step.args.upper]) {
        if ('param' in limit) {
          if (!Object.hasOwn(workflow.parameters ?? {}, limit.param))
            throw new Error(`Define the parameter ${limit.param} before saving this block.`)
          parameters[limit.param] = workflow.parameters![limit.param]
        }
      }
    }
    earlier.add(step.id)
  }
  return structuredClone({id: crypto.randomUUID(), name: name.trim(), steps, resources, parameters})
}

function availableName(name: string, taken: Set<string>) {
  let id = name
  let next = 2
  while (taken.has(id)) {
    const suffix = '-' + next++
    id = name.slice(0, 64 - suffix.length) + suffix
  }
  taken.add(id)
  return id
}

export function insertBlock(workflow: Workflow, block: Pick<Block, 'steps' | 'resources' | 'parameters'>, index: number): Workflow {
  if (workflow.steps.length + block.steps.length > 100)
    throw new Error('This block would exceed the workflow limit of 100 steps.')
  const used = new Set(workflow.steps.map(step => step.id))
  const ids = new Map(block.steps.map(step => [step.id, availableName(step.id, used)]))
  const resources = {...workflow.resources}
  const parameters = {...workflow.parameters}
  const addDependencies = <T,>(destination: Record<string, T>, incoming: Record<string, T>) => {
    const names = new Map<string, string>()
    const taken = new Set(Object.keys(destination))
    for (const [name, value] of Object.entries(incoming)) {
      const target = availableName(name, taken)
      destination[target] = structuredClone(value)
      names.set(name, target)
    }
    return names
  }
  const resourceNames = addDependencies(resources, block.resources)
  const parameterNames = addDependencies(parameters, block.parameters)
  if (Object.keys(resources).length > 100 || Object.keys(parameters).length > 100)
    throw new Error('This block would exceed the resource or parameter limit.')
  const rebind = (reference: Ref) => {
    const [source, output] = reference.ref.split('.')
    return {ref: `${ids.get(source) ?? source}.${output}`}
  }
  const steps = block.steps.map(original => {
    const step = structuredClone(original)
    step.id = ids.get(step.id)!
    if (step.when) step.when.check = ids.get(step.when.check) ?? step.when.check
    if (step.type === 'measure') step.resource = resourceNames.get(step.resource) ?? step.resource
    if ('input' in step.args) step.args.input = rebind(step.args.input)
    if ('source' in step.args) step.args.source = rebind(step.args.source)
    if (step.type === 'assert_range') {
      for (const limit of [step.args.lower, step.args.upper])
        if ('param' in limit) limit.param = parameterNames.get(limit.param) ?? limit.param
    }
    return step
  })
  return {...workflow, steps: workflow.steps.toSpliced(index, 0, ...steps), resources, parameters}
}
