import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';

export function useFilterState(defaults = {}) {
  const [searchParams, setSearchParams] = useSearchParams();

  const filters = useMemo(() => {
    const result = { ...defaults };
    for (const key of Object.keys(defaults)) {
      const value = searchParams.get(key);
      if (value !== null) {
        result[key] = value;
      }
    }
    return result;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const setFilter = useCallback((key, value) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value === null ||
          value === undefined ||
          value === '' ||
          value === defaults[key]) {
        next.delete(key);
      } else {
        next.set(key, String(value));
      }
      return next;
    }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [setSearchParams]);

  const setFilters = useCallback((updates) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      for (const [key, value] of Object.entries(updates)) {
        if (value === null ||
            value === undefined ||
            value === '' ||
            value === defaults[key]) {
          next.delete(key);
        } else {
          next.set(key, String(value));
        }
      }
      return next;
    }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [setSearchParams]);

  const clearFilters = useCallback(() => {
    setSearchParams({}, { replace: true });
  }, [setSearchParams]);

  const hasActiveFilters = useMemo(() => {
    return Object.keys(defaults).some((key) =>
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
