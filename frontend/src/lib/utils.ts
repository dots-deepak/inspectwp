import { type ClassValue, clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

/**
 * Merge class names, with later Tailwind utilities winning over earlier ones.
 *
 * `clsx` handles conditionals; `twMerge` resolves conflicts. Without the second, a
 * component whose base is `p-4` and whose caller passes `p-6` renders with both, and which
 * one applies depends on stylesheet order — a bug that appears only in production builds.
 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
