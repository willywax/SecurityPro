import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { Loader2 } from 'lucide-react';

const ProtectedRoute = ({ children }) => {
  const { isAuthenticated, loading, user } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50" data-testid="loading-screen">
        <div className="flex flex-col items-center gap-4">
          <Loader2 className="w-8 h-8 text-[#0F172A] animate-spin" />
          <p className="text-slate-500 text-sm">Loading...</p>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (user?.role === 'site_manager') {
    const allowed = /^\/(sites|employees)(\/[^/]+)?$/.test(location.pathname)
      || /^\/daily-logs(\/[^/]+)?$/.test(location.pathname)
      || location.pathname === '/events';
    if (!allowed || ['/sites/new', '/employees/new'].includes(location.pathname)) {
      return <Navigate to="/sites" replace />;
    }
  }
  return children;
};

export default ProtectedRoute;
