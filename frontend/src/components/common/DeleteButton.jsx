import { useState } from 'react'
import { LoadingButton } from './LoadingButton'
import { Button } from "@/components/ui/button"

export function DeleteButton({ loading, onConfirm, itemName = "this item", ...props }) {
  const [confirming, setConfirming] = useState(false)

  if (confirming) {
    return (
      <div className="flex gap-2">
        <LoadingButton loading={loading} variant="destructive" size="sm" onClick={onConfirm}>
          Confirm Delete
        </LoadingButton>
        <Button variant="ghost" size="sm" onClick={() => setConfirming(false)} disabled={loading}>
          Cancel
        </Button>
      </div>
    )
  }

  return (
    <Button variant="destructive" size="sm" onClick={() => setConfirming(true)} {...props}>
      Delete
    </Button>
  )
}
