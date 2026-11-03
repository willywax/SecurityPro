import { usePermission } from '@/hooks/usePermission';

export default function PermissionGate({ module, action = 'view', children, fallback = null }) {
  const { can } = usePermission();
  return can(module, action) ? children : fallback;
}
