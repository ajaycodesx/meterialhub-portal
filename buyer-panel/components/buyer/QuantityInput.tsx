'use client';

import { useEffect, useState } from 'react';
import { Input } from '../ui/Input';

export function QuantityInput({ value, min, max, onCommit, ...props }: {
  value: number;
  min: number;
  max: number;
  onCommit: (value: number) => void;
  'aria-label': string;
}) {
  const [draft, setDraft] = useState(String(value));

  useEffect(() => setDraft(String(value)), [value]);

  function commit() {
    const parsed = Number(draft);
    const next = draft.trim() && Number.isSafeInteger(parsed)
      ? Math.max(min, Math.min(max, parsed)) : value;
    setDraft(String(next));
    if (next !== value) onCommit(next);
  }

  return <Input {...props} type="text" inputMode="numeric" value={draft}
    onChange={event => setDraft(event.target.value.replace(/[^0-9]/g, ''))}
    onBlur={commit} onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur(); }}
    className="text-center" />;
}
