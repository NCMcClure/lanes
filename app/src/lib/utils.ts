import { type ClassValue, clsx } from 'clsx';
import { extendTailwindMerge } from 'tailwind-merge';

/**
 * Told the house's own sizes, tracking and leading (house-theme.css), so that
 * `text-label` is known as a size and not taken for a colour that a later
 * `text-muted-foreground` would replace. The upstream names (`text-sm`,
 * `tracking-tight`) are tailwind-merge's own already.
 */
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: ['label', 'small', 'body', 'h3', 'lead', 'h2', 'title', 'display'],
      tracking: ['label', 'head', 'title'],
      leading: ['body'],
    },
  },
});

/** Joins class names, a later utility winning over an earlier one it conflicts with (shadcn's helper). */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
