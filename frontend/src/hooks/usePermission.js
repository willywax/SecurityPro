import { useAuth } from '@/context/AuthContext';

export const isZoneManager = (role) => role === 'zone_manager';
export const isSiteManager = (role) => role === 'site_manager';

export function hasPermission(role, module, action = 'view') {
  if (!role) return false;
  // Preserve existing inline checks for all established roles.
  if (!isSiteManager(role)) return true;
  if (['hr', 'clients', 'sites', 'assets'].includes(module)) return action === 'view';
  if (['daily_logs', 'events'].includes(module)) return ['view', 'create'].includes(action);
  return false;
}

export function usePermission() {
  const { user } = useAuth();
  return {
    can: (module, action = 'view') => hasPermission(user?.role, module, action),
    isSiteManager: isSiteManager(user?.role),
    isZoneManager: isZoneManager(user?.role),
  };
}
