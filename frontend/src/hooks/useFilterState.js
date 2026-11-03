import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';

const isEmpty = (value) => value === null || value === undefined || value === '';

/**
 * List-page filters/pagination stored in the URL query string.
 *
 * - Only keys present in `defaults` are read; values are strings.
 * - Values equal to the default (or empty) are omitted from the URL; writes use `replace: true`.
 * - If `defaults` contains `pageKey` (default `page`), that key is sanitised on read (anything that is not a
 *   positive integer falls back to the default) and is reset to its default whenever any *other* key is changed
 *   without also setting `pageKey` explicitly.
 * - `clearFilters` only removes the keys this hook owns, so several instances can share one URL.
 * - `hasActiveFilters` ignores the page key (pagination is not a filter).
 */
export function useFilterState(defaults = {}, { pageKey = 'page' } = {}) {
  const [searchParams, setSearchParams] = useSearchParams();
  const hasPage = Object.prototype.hasOwnProperty.call(defaults, pageKey);

  const filters = useMemo(() => {
    const result = { ...defaults };
    for (const key of Object.keys(defaults)) {
      const value = searchParams.get(key);
      if (value !== null) {
        result[key] = value;
      }
    }
    if (hasPage && !/^[1-9]\d*$/.test(String(result[pageKey]))) {
      result[pageKey] = defaults[pageKey];
    }
    return result;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const apply = useCallback((next, updates) => {
    const keys = Object.keys(updates);
    if (hasPage && !keys.includes(pageKey) && keys.length > 0) {
      next.delete(pageKey);
    }
    for (const [key, value] of Object.entries(updates)) {
      if (isEmpty(value) || value === defaults[key]) {
        next.delete(key);
      } else {
        next.set(key, String(value));
      }
    }
    return next;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasPage, pageKey]);

  const setFilters = useCallback((updates) => {
    setSearchParams((prev) => apply(new URLSearchParams(prev), updates), { replace: true });
  }, [setSearchParams, apply]);

  const setFilter = useCallback((key, value) => setFilters({ [key]: value }), [setFilters]);

  const clearFilters = useCallback(() => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      for (const key of Object.keys(defaults)) next.delete(key);
      return next;
    }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [setSearchParams]);

  const hasActiveFilters = useMemo(() => {
    return Object.keys(defaults).some((key) =>
      key !== pageKey &&
      searchParams.has(key) &&
      searchParams.get(key) !== defaults[key]
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  return {
    filters, setFilter,
    setFilters, clearFilters,
    hasActiveFilters,
  };
}
