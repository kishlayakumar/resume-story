import * as React from 'react';
import { cn } from '@/lib/utils';

/** The one field-label style, shared with `Dropdown`'s built-in label. */
export const labelClass = 'font-sans text-sm font-medium leading-none text-ink';

const Label = React.forwardRef<HTMLLabelElement, React.LabelHTMLAttributes<HTMLLabelElement>>(
  ({ className, children, ...props }, ref) => (
    <label
      ref={ref}
      className={cn(
        labelClass,
        'peer-disabled:cursor-not-allowed peer-disabled:opacity-70',
        className
      )}
      {...props}
    >
      {children}
    </label>
  )
);
Label.displayName = 'Label';

export { Label };
