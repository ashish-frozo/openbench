import { expect, test } from '@playwright/test'
import type { Workflow } from '../../web/src/model'
import { workflowChanges } from '../../web/src/workflow-changes'

test('restore selected saved changes while preserving other draft edits', () => {
  const saved: Workflow = {id: 'trial', name: 'Original', schema_version: '1.0', steps: [
    {id: 'note', type: 'note', args: {text: 'Original note'}},
    {id: 'report', type: 'report', args: {}},
  ]}
  const draft: Workflow = {...saved, name: 'Renamed', steps: [
    {id: 'note', type: 'note', args: {text: 'New note'}},
  ]}
  const next = structuredClone(draft)
  const changes = workflowChanges(draft, saved)
  expect(changes.map(row => row.label)).toEqual(['name', 'Step sequence', 'Step note'])
  changes[1].apply(next)
  expect(next.steps).toEqual([draft.steps[0], saved.steps[1]])
  changes[2].apply(next)
  expect(next).toEqual({...saved, name: 'Renamed'})
})
