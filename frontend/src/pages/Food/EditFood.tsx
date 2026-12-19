import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useFoodStore } from '@/store/foodStore'
import { usePageTitle } from '@/components/layout/PageTitleContext'
import QuantityFields from '@/components/food/QuantityFields'
import Loading from '@/components/common/Loading'
import Spinner from '@/components/common/Spinner'

/**
 * A saved food's own details, edited on their own (FF-0143).
 *
 * Changing macros used to be a side effect of logging the food: the old full editor
 * submitted createFood with the food id and rewrote this record on the way past. This
 * screen edits the food and nothing else - no diary entry is written, and past entries
 * keep their own snapshot - so fixing a value is a deliberate act. The re-add screen
 * opens it from the food card; saving returns there with the corrected values.
 */
export default function EditFood() {
  const { foodId } = useParams<{ foodId: string }>()
  const navigate = useNavigate()
  const { setTitle } = usePageTitle()
  const { foods, isLoading, fetchFoods, updateFood, error, clearError } = useFoodStore()

  const food = foods.find(f => String(f.id) === foodId)
  const [loadedId, setLoadedId] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [brand, setBrand] = useState('')
  const [calories, setCalories] = useState('')
  const [protein, setProtein] = useState('')
  const [carbs, setCarbs] = useState('')
  const [fat, setFat] = useState('')
  const [servingAmount, setServingAmount] = useState('')
  const [servingUnit, setServingUnit] = useState('serving')
  const [servingText, setServingText] = useState('')
  const [barcode, setBarcode] = useState('')
  const [validation, setValidation] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  setTitle('Edit food')

  // Fill the form once per food; a later refetch (after saving) must not clobber edits.
  useEffect(() => {
    if (!food || loadedId === String(food.id)) return
    setLoadedId(String(food.id))
    setName(food.name)
    setBrand(food.brand || '')
    setCalories(String(food.calories))
    setProtein(String(food.protein_g ?? 0))
    setCarbs(String(food.carbs_g ?? 0))
    setFat(String(food.fat_g ?? 0))
    setServingAmount(food.serving_amount ? String(food.serving_amount) : '')
    setServingUnit(food.serving_unit || 'serving')
    setServingText(food.serving_size || '')
    setBarcode(food.barcode_id || '')
  }, [food, loadedId])

  useEffect(() => {
    clearError()
    fetchFoods()
  }, [fetchFoods, clearError])

  const structured = !!food?.serving_amount

  const onSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!food || isSubmitting) return
    const cal = Number(calories)
    if (!name.trim()) return setValidation('The food needs a name.')
    if (!Number.isInteger(cal) || cal <= 0) return setValidation('Calories must be a positive whole number.')
    for (const [label, value] of [['Protein', protein], ['Carbs', carbs], ['Fat', fat]] as const) {
      const grams = Number(value || 0)
      if (!Number.isFinite(grams) || grams < 0) return setValidation(`${label} must be zero or more grams.`)
    }
    if (structured && (!Number(servingAmount) || Number(servingAmount) <= 0)) {
      return setValidation('Serving size must be a positive amount.')
    }
    setValidation(null)
    setIsSubmitting(true)
    try {
      await updateFood(String(food.id), {
        name: name.trim(),
        calories: cal,
        protein_g: Number(protein || 0),
        carbs_g: Number(carbs || 0),
        fat_g: Number(fat || 0),
        brand: brand.trim() || null,
        // A blank barcode means "leave the scanned code alone", never "delete it".
        barcode_id: barcode.trim(),
        ...(structured
          ? { serving_amount: Number(servingAmount), serving_unit: servingUnit }
          : { serving_size: servingText.trim() }),
      })
      navigate(-1)
    } catch {
      // The store owns the error message; stay on the form so nothing is lost.
    } finally {
      setIsSubmitting(false)
    }
  }

  if (isLoading && !food && !loadedId) {
    return <div className="bg-[#f2f2f2] flex justify-center py-12"><Loading text="Loading food..." /></div>
  }

  if (!food) {
    return (
      <div className="bg-[#f2f2f2] p-4">
        <p role="alert" className="bg-mfp-error/10 border border-mfp-error/20 text-mfp-error rounded-lg p-3">
          That food is no longer in your database.
        </p>
        <button type="button" onClick={() => navigate(-1)} className="mt-3 text-sm text-[#185ADB]">← Back</button>
      </div>
    )
  }

  const inputClass = 'w-full px-3 py-2.5 border border-gray-300 rounded-lg text-mfp-text bg-[#fafafa] focus:border-mfp-blue focus:ring-1 focus:ring-mfp-blue outline-none'

  return (
    <div className="bg-[#f2f2f2] pb-6">
      <div className="bg-white border-b border-[#e0e0e0] px-4 py-3 flex items-center justify-between sticky top-0 z-10">
        <button type="button" onClick={() => navigate(-1)} className="text-[#185ADB] text-sm font-medium">← Back</button>
        <h1 className="font-bold text-mfp-text">{food.name}</h1>
        <button
          type="submit"
          form="edit-food-form"
          disabled={isSubmitting}
          aria-label={isSubmitting ? 'Saving food' : 'Submit'}
          className="min-w-[84px] flex items-center justify-end gap-2 text-[#185ADB] disabled:opacity-50"
        >
          {isSubmitting ? <span role="status" className="flex items-center gap-2 text-sm"><Spinner />Saving…</span>
            : <svg xmlns="http://www.w3.org/2000/svg" className="w-7 h-7" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>}
        </button>
      </div>

      <form id="edit-food-form" onSubmit={onSubmit} className="p-4 space-y-4">
        {error && (
          <div className="bg-mfp-error/10 border border-mfp-error/20 text-mfp-error rounded-lg p-3">
            <p className="text-sm">{error}</p>
          </div>
        )}
        {validation && <p role="alert" className="text-sm text-mfp-error">{validation}</p>}

        <div className="bg-white rounded-lg p-4">
          <label htmlFor="edit-food-name" className="block text-sm font-medium text-mfp-text mb-2">Food Name</label>
          <input id="edit-food-name" type="text" value={name} maxLength={120}
            onChange={e => setName(e.target.value)} className={inputClass} />
        </div>

        <div className="bg-white rounded-lg p-4">
          <label htmlFor="edit-food-brand" className="block text-sm font-medium text-mfp-text mb-2">Brand (optional)</label>
          <input id="edit-food-brand" type="text" value={brand} maxLength={100}
            onChange={e => setBrand(e.target.value)} className={inputClass} />
        </div>

        <div className="bg-white rounded-lg p-4">
          <label htmlFor="edit-food-calories" className="block text-sm font-medium text-mfp-text mb-2">Calories per serving</label>
          <input id="edit-food-calories" type="number" min="1" step="1" value={calories}
            onChange={e => setCalories(e.target.value)} className={`${inputClass} text-2xl font-bold text-center`} />
          <div className="text-center text-xs text-[#757575] mt-1">kcal</div>
        </div>

        <div className="bg-white rounded-lg p-4">
          <div className="grid grid-cols-3 gap-3">
            {([['Protein', protein, setProtein], ['Carbs', carbs, setCarbs], ['Fat', fat, setFat]] as const).map(([label, value, set]) => (
              <div key={label} className="text-center">
                <label className="block text-xs text-[#757575] mb-1.5 uppercase tracking-wider">{label}</label>
                <input type="number" min="0" step="0.1" value={value} aria-label={`${label} (g)`}
                  onChange={e => set(e.target.value)}
                  className="w-full px-2 py-2.5 border border-gray-300 rounded-lg text-center text-mfp-text bg-[#fafafa]" />
              </div>
            ))}
          </div>
          <div className="text-center text-xs text-[#757575] mt-1.5">grams per serving</div>
        </div>

        {structured ? (
          <div className="bg-white rounded-lg p-4">
            <QuantityFields label="Serving size" amount={servingAmount} unit={servingUnit}
              onAmount={setServingAmount} onUnit={setServingUnit} />
            <p className="text-xs text-[#757575] mt-2">The nutrition above is for this amount.</p>
          </div>
        ) : (
          <div className="bg-white rounded-lg p-4">
            <label htmlFor="edit-food-serving" className="block text-sm font-medium text-mfp-text mb-2">Serving size (optional)</label>
            <input id="edit-food-serving" type="text" value={servingText} maxLength={255}
              onChange={e => setServingText(e.target.value)} className={inputClass} />
          </div>
        )}

        <div className="bg-white rounded-lg p-4">
          <label htmlFor="edit-food-barcode" className="block text-sm font-medium text-mfp-text mb-2">Barcode ID (optional)</label>
          <input id="edit-food-barcode" type="text" value={barcode} maxLength={100}
            onChange={e => setBarcode(e.target.value)} className={inputClass} />
          <p className="text-xs text-[#757575] mt-2">Leave it as it is to keep a scanned code; clearing this field never deletes one.</p>
        </div>
      </form>
    </div>
  )
}