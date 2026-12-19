import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import EditFood from '@/pages/Food/EditFood'

// FF-0143: a saved food's details, edited on their own. Saving writes the food and
// returns to wherever the editor was opened; it must not log anything.

const food = {
  id: '7', name: 'Oatmeal', calories: 300, protein_g: 10, carbs_g: 40, fat_g: 8,
  serving_amount: 1, serving_unit: 'cup', serving_size: '1 cup', brand: 'OldBrand',
  barcode_id: '0123456789012', user_id: '1', created_at: '2026-10-01T00:00:00',
}

const updateFood = jest.fn(async () => food)
const fetchFoods = jest.fn()
const clearError = jest.fn()
jest.mock('@/store/foodStore', () => ({
  useFoodStore: () => ({
    foods: [food], isLoading: false, error: null, fetchFoods, clearError, updateFood,
  }),
}))
jest.mock('@/components/layout/PageTitleContext', () => ({
  usePageTitle: () => ({ setTitle: jest.fn() }),
}))

const at = (entries: string[]) => render(
  <MemoryRouter initialEntries={entries}><Routes>
    <Route path="/food/:foodId/edit" element={<EditFood />} />
    <Route path="/dashboard" element={<div>Origin</div>} />
  </Routes></MemoryRouter>
)

beforeEach(() => {
  jest.clearAllMocks()
  updateFood.mockResolvedValue(food)
})

it('prefills the food and saves only the food, then returns', async () => {
  at(['/dashboard', '/food/7/edit'])

  expect(screen.getByLabelText('Food Name')).toHaveValue('Oatmeal')
  expect(screen.getByLabelText('Calories per serving')).toHaveValue(300)
  expect(screen.getByLabelText('Serving size amount')).toHaveValue(1)

  fireEvent.change(screen.getByLabelText('Calories per serving'), { target: { value: '120' } })
  fireEvent.click(screen.getByRole('button', { name: 'Submit' }))

  await waitFor(() => expect(updateFood).toHaveBeenCalledWith('7', expect.objectContaining({
    name: 'Oatmeal', calories: 120, serving_amount: 1, serving_unit: 'cup',
    barcode_id: '0123456789012',
  })))
  expect(await screen.findByText('Origin')).toBeInTheDocument()
})

it('refuses an empty name without calling the server', async () => {
  at(['/dashboard', '/food/7/edit'])

  fireEvent.change(screen.getByLabelText('Food Name'), { target: { value: '   ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Submit' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('The food needs a name.')
  expect(updateFood).not.toHaveBeenCalled()
})

it('sends a cleared barcode as blank so the server keeps the scanned code', async () => {
  at(['/dashboard', '/food/7/edit'])

  fireEvent.change(screen.getByLabelText('Barcode ID (optional)'), { target: { value: '' } })
  fireEvent.click(screen.getByRole('button', { name: 'Submit' }))

  await waitFor(() => expect(updateFood).toHaveBeenCalledWith('7', expect.objectContaining({ barcode_id: '' })))
})