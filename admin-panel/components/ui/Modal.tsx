'use client';

import React, { useEffect } from 'react';
import { FaXmark } from 'react-icons/fa6';

export type ModalMaxWidth = 'sm' | 'md' | 'lg' | 'xl' | '2xl' | '3xl' | '4xl' | '5xl';

export interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  icon?: React.ReactNode;
  iconBg?: string;
  iconColor?: string;
  title?: string;
  subtitle?: string;
  maxWidth?: ModalMaxWidth;
  children: React.ReactNode;
  footer?: React.ReactNode;
  className?: string;
  bodyClassName?: string;
}

export const Modal: React.FC<ModalProps> = ({
  isOpen,
  onClose,
  icon,
  iconBg = 'bg-orange-500/15 border border-orange-500/20',
  iconColor = 'text-[#FF6500]',
  title,
  subtitle,
  maxWidth = 'lg',
  children,
  footer,
  className = '',
  bodyClassName = ''
}) => {
  useEffect(() => {
    if (!isOpen) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const getMaxWidthClass = (width: ModalMaxWidth): string => {
    switch (width) {
      case 'sm':
        return 'max-w-sm';
      case 'md':
        return 'max-w-md';
      case 'lg':
        return 'max-w-lg';
      case 'xl':
        return 'max-w-xl';
      case '2xl':
        return 'max-w-2xl';
      case '3xl':
        return 'max-w-3xl';
      case '4xl':
        return 'max-w-4xl';
      case '5xl':
        return 'max-w-5xl';
      default:
        return 'max-w-lg';
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-4 bg-black/60 backdrop-blur-md animate-in fade-in duration-200">
      <div 
        className="fixed inset-0"
        onClick={onClose}
        aria-hidden="true"
      />

      <div
        role="dialog"
        data-form-theme="dark"
        aria-modal="true"
        className={`relative z-10 bg-[#0d1527] border border-slate-800/90 text-white rounded-3xl shadow-2xl shadow-black/50 flex flex-col w-full max-h-[90vh] overflow-hidden transition-all duration-300 [&_label]:!text-[#e6f7ff] ${getMaxWidthClass(
          maxWidth
        )} ${className}`}
      >
        {(icon || title) && (
          <div className="p-5 sm:p-6 pb-4 border-b border-slate-800/80 flex items-center justify-between gap-3 shrink-0">
            <div className="flex items-center gap-3 sm:gap-3.5 min-w-0 flex-1">
              {icon && (
                <div
                  className={`h-10 w-10 sm:h-11 sm:w-11 rounded-2xl ${iconBg} ${iconColor} flex items-center justify-center shrink-0 shadow-xs`}
                >
                  {icon}
                </div>
              )}
              <div className="min-w-0 flex-1">
                {title && (
                  <h3 className="text-base sm:text-lg font-medium text-white tracking-tight leading-snug break-words">
                    {title}
                  </h3>
                )}
                {subtitle && (
                  <p className="text-xs text-slate-400 font-normal mt-0.5 break-words leading-relaxed">
                    {subtitle}
                  </p>
                )}
              </div>
            </div>

            <button
              type="button"
              onClick={onClose}
              className="h-11 w-11 rounded-xl hover:bg-[#253248] text-slate-400 hover:text-white flex items-center justify-center transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-400 cursor-pointer shrink-0"
              title="Close dialog"
              aria-label="Close"
            >
              <FaXmark className="h-4 w-4" />
            </button>
          </div>
        )}

        <div className={`p-5 sm:p-6 overflow-y-auto flex-1 scrollbar-none ${bodyClassName}`}>
          {children}
        </div>

        {footer && (
          <div className="p-4 sm:p-5 px-5 sm:px-6 border-t border-slate-800/80 bg-[#090f1d] shrink-0 flex flex-wrap items-center justify-end gap-3">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
};
