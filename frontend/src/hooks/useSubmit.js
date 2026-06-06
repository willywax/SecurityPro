import { useState } from 'react'

export function useSubmit(mutationFn, options = {}) {
  const [loading, setLoading] = useState(false)

  const submit = async (...args) => {
    if (loading) return
    setLoading(true)
    try {
      const result = await mutationFn(...args)
      options.onSuccess?.(result)
      return result
    } catch (error) {
      options.onError?.(error)
      throw error
    } finally {
      setLoading(false)
    }
  }

  return { submit, loading }
}
