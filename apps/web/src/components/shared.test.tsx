import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, builder, manager } from '../api'
import { Empty, Failure, onboarding, Skeleton } from './shared'
import { Button } from './ui/button'

afterEach(cleanup)

describe('foundation UI', () => {
  it('renders task-specific empty and loading states', () => {
    render(<><Empty title="No projects yet" detail="Create your first project." /><Skeleton /></>)
    expect(screen.getByRole('heading', { name: 'No projects yet' })).toBeTruthy()
    expect(screen.getByRole('status', { name: 'Loading' })).toBeTruthy()
  })

  it('renders an API error and provides a functional retry', () => {
    const retry = vi.fn()
    render(<Failure error={new ApiError(403, 'permission_denied', 'Access was denied.')} retry={retry} />)
    expect(screen.getByRole('alert').textContent).toContain('Access was denied.')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(retry).toHaveBeenCalledOnce()
  })

  it('uses native button semantics for disabled actions', () => {
    const action = vi.fn()
    render(<Button disabled onClick={action}>Save changes</Button>)
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(action).not.toHaveBeenCalled()
  })

  it('keeps the four-step onboarding preview and role capabilities', () => {
    expect(onboarding).toHaveLength(4)
    expect(onboarding[1]).toMatchObject({ title: 'Configure Project', phase: 2 })
    expect(onboarding[2]).toMatchObject({ title: 'Generate Pipeline', phase: 3 })
    expect(manager('administrator')).toBe(true)
    expect(manager('developer')).toBe(false)
    expect(builder('viewer')).toBe(false)
    expect(builder('developer')).toBe(true)
  })
})
