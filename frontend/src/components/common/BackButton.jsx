import { useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { Button } from '@/components/ui/button';

/**
 * Back arrow for detail/create pages. Goes to the previous in-app page when there is one (keeps list filters
 * in the URL), otherwise to `to`.
 */
export function BackButton({ to = '/', label = 'Back', className = '' }) {
  const navigate = useNavigate();
  const location = useLocation();
  const canGoBack = location.key && location.key !== 'default';
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      aria-label={label}
      title={label}
      className={className}
      onClick={() => (canGoBack ? navigate(-1) : navigate(to))}
      data-testid="back-button"
    >
      <ArrowLeft className="w-5 h-5" />
    </Button>
  );
}

export default BackButton;
