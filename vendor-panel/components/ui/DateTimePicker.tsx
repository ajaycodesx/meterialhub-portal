'use client';

import { useEffect, useId, useState } from 'react';
import { FaCalendarDays, FaChevronLeft, FaChevronRight } from 'react-icons/fa6';
import { Select } from './Select';

interface DateTimePickerProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  withTime?: boolean;
  max?: string;
  disabled?: boolean;
}

const pad = (value: number) => String(value).padStart(2, '0');
const months = Array.from({ length: 12 }, (_, month) => ({
  value: month, label: new Date(2024, month, 1).toLocaleString('en-IN', { month: 'long' }),
}));
const hours = Array.from({ length: 24 }, (_, value) => ({ value: pad(value), label: pad(value) }));
const minutes = Array.from({ length: 60 }, (_, value) => ({ value: pad(value), label: pad(value) }));

export function DateTimePicker({ label, value, onChange, withTime = false, max, disabled = false }: DateTimePickerProps) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const selectedDate = value.slice(0, 10);
  const selectedTime = value.includes('T') ? value.slice(11, 16) : '00:00';
  const parsed = /^\d{4}-\d{2}-\d{2}$/.test(selectedDate)
    ? new Date(Number(selectedDate.slice(0, 4)), Number(selectedDate.slice(5, 7)) - 1, Number(selectedDate.slice(8, 10)))
    : null;
  const [view, setView] = useState(() => {
    const date = parsed || new Date();
    return { year: date.getFullYear(), month: date.getMonth() };
  });
  const [yearDraft, setYearDraft] = useState(String(view.year));
  const [calendarError, setCalendarError] = useState('');

  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.stopPropagation();
        setOpen(false);
        document.getElementById(id)?.focus();
      }
    }
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [open, id]);

  function changeMonth(delta: number) {
    const next = new Date(view.year, view.month + delta, 1);
    setView({ year: next.getFullYear(), month: next.getMonth() });
    setYearDraft(String(next.getFullYear()));
  }

  function selectDate(day: number) {
    const date = `${view.year}-${pad(view.month + 1)}-${pad(day)}`;
    onChange(withTime ? `${date}T${selectedTime}` : date);
    setCalendarError('');
    if (!withTime) setOpen(false);
  }

  const firstWeekday = new Date(view.year, view.month, 1).getDay();
  const days = new Date(view.year, view.month + 1, 0).getDate();
  const display = parsed
    ? `${parsed.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}${withTime ? ` · ${selectedTime}` : ''}`
    : 'Select date';

  return (
    <div className="w-full min-w-0 space-y-1.5">
      <span data-ui-date-label className="block text-xs font-medium text-slate-700">{label}</span>
      <button id={id} data-ui-select-trigger type="button" disabled={disabled} aria-label={`${label}: ${display}`}
        aria-expanded={open} aria-controls={`${id}-calendar`} onClick={() => {
          if (!open && parsed) {
            setView({ year: parsed.getFullYear(), month: parsed.getMonth() });
            setYearDraft(String(parsed.getFullYear()));
          }
          setOpen(!open);
        }}
        className="flex h-11 w-full items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 px-3.5 text-left text-xs font-medium text-slate-800 transition-colors hover:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-[#FF6500]/20 disabled:cursor-not-allowed disabled:opacity-50">
        <span className="min-w-0 break-words">{display}</span><FaCalendarDays className="h-4 w-4 shrink-0 text-[#FF6500]" />
      </button>
      {open && <div id={`${id}-calendar`} data-ui-calendar className="w-full min-w-0 space-y-3 rounded-2xl border border-slate-200 bg-white p-3 shadow-lg">
        <div className="grid grid-cols-[auto_minmax(0,1fr)_5.5rem_auto] items-end gap-2">
          <button data-ui-calendar-nav type="button" aria-label="Previous month" onClick={() => changeMonth(-1)}
            className="flex h-11 w-10 items-center justify-center rounded-xl bg-slate-50 text-slate-700 hover:bg-orange-50"><FaChevronLeft /></button>
          <Select value={view.month} options={months} onChange={month => setView({ ...view, month: Number(month) })} />
          <label className="min-w-0 text-[10px] text-slate-500">Year
            <input aria-label="Year" inputMode="numeric" maxLength={4} value={yearDraft} onChange={event => setYearDraft(event.target.value.replace(/\D/g, ''))}
              onBlur={() => {
                const year = Number(yearDraft);
                if (/^\d{4}$/.test(yearDraft) && year >= 1000 && year <= 9999) {
                  setView({ ...view, year });
                  setCalendarError('');
                } else {
                  setYearDraft(String(view.year));
                  setCalendarError('Enter a four-digit year.');
                }
              }}
              className="h-11 w-full rounded-xl border border-slate-200 bg-slate-50 px-2 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#FF6500]/20" />
          </label>
          <button data-ui-calendar-nav type="button" aria-label="Next month" onClick={() => changeMonth(1)}
            className="flex h-11 w-10 items-center justify-center rounded-xl bg-slate-50 text-slate-700 hover:bg-orange-50"><FaChevronRight /></button>
        </div>
        {calendarError && <p role="alert" className="text-xs text-rose-700">{calendarError}</p>}
        <div className="grid grid-cols-7 gap-1 text-center text-[10px] font-medium text-slate-500" aria-hidden="true">
          {['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((day, index) => <span key={index}>{day}</span>)}
        </div>
        <div className="grid grid-cols-7 gap-1" aria-label="Calendar days">
          {Array.from({ length: firstWeekday }, (_, index) => <span key={`empty-${index}`} />)}
          {Array.from({ length: days }, (_, index) => {
            const day = index + 1;
            const date = `${view.year}-${pad(view.month + 1)}-${pad(day)}`;
            return <button key={day} data-ui-calendar-day type="button" aria-label={new Date(view.year, view.month, day).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })}
              aria-pressed={date === selectedDate} disabled={Boolean(max && date > max.slice(0, 10))}
              onClick={() => selectDate(day)}
              className={`flex h-9 items-center justify-center rounded-lg text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-30 ${date === selectedDate ? 'bg-[#FF6500] text-white' : 'text-slate-700 hover:bg-orange-50'}`}>{day}</button>;
          })}
        </div>
        {withTime && <div className="grid w-full grid-cols-2 gap-2 border-t border-slate-100 pt-3">
          <Select label="Hour" value={selectedTime.slice(0, 2)} options={hours} disabled={!selectedDate}
            onChange={hour => onChange(`${selectedDate}T${hour}:${selectedTime.slice(3, 5)}`)} />
          <Select label="Minute" value={selectedTime.slice(3, 5)} options={minutes} disabled={!selectedDate}
            onChange={minute => onChange(`${selectedDate}T${selectedTime.slice(0, 2)}:${minute}`)} />
        </div>}
        <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-2">
          {value && <button data-ui-calendar-clear type="button" onClick={() => { onChange(''); setOpen(false); }}
            className="rounded-xl px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100">Clear</button>}
          <button type="button" onClick={() => setOpen(false)}
            className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800">Done</button>
        </div>
      </div>}
    </div>
  );
}
