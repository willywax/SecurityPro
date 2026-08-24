import { useState } from 'react';
import { CheckCircle2, AlertTriangle, XCircle, ChevronDown, ChevronUp, Loader2 } from 'lucide-react';
import { Card, CardContent } from '../ui/card';

export const SECTION_LABELS = {
  basic_details: 'Basic Details',
  photo: 'Profile Photo',
  bank_details: 'Bank Details',
  referee: 'Referee',
  next_of_kin: 'Next of Kin',
  contract: 'Contract',
  assets: 'Assets',
  documents: 'Documents',
};

const SECTION_HINTS = {
  basic_details: 'Missing required fields',
  photo: 'Upload a profile photo',
  bank_details: 'Add a bank account',
  referee: 'Add a referee',
  next_of_kin: 'Add a next of kin',
  contract: 'No active contract',
  assets: 'Issue required kit items',
  documents: 'Upload a document',
};

// Maps a completion section to the employee-detail tab that can fix it.
export const SECTION_TAB_MAP = {
  basic_details: 'profile',
  photo: 'profile',
  bank_details: 'bank',
  referee: 'referees',
  next_of_kin: 'nextofkin',
  contract: 'contracts',
  assets: 'assets',
  documents: 'documents',
};

const TAB_SECTIONS_MAP = Object.entries(SECTION_TAB_MAP).reduce((acc, [section, tab]) => {
  (acc[tab] = acc[tab] || []).push(section);
  return acc;
}, {});

// Average of the completion percents belonging to a given detail tab (e.g. "profile"
// combines basic_details + photo). Returns null when the tab has no scored section.
export const getTabCompletionPercent = (sections, tabValue) => {
  const keys = TAB_SECTIONS_MAP[tabValue];
  if (!keys || !sections) return null;
  const percents = keys.map((k) => sections[k]?.percent ?? 0);
  return Math.round(percents.reduce((a, b) => a + b, 0) / percents.length);
};

const statusColors = (percent) => {
  if (percent >= 100) return { ring: '#10b981', text: 'text-emerald-600' };
  if (percent >= 75) return { ring: '#f59e0b', text: 'text-amber-600' };
  if (percent >= 50) return { ring: '#f97316', text: 'text-orange-600' };
  return { ring: '#ef4444', text: 'text-red-600' };
};

export const TabStatusIcon = ({ percent, className = 'w-3.5 h-3.5 ml-1.5' }) => {
  if (percent == null) return null;
  if (percent >= 100) return <CheckCircle2 className={`${className} text-emerald-500`} />;
  if (percent > 0) return <AlertTriangle className={`${className} text-amber-500`} />;
  return <XCircle className={`${className} text-red-500`} />;
};

const SectionRow = ({ section, info, onClick }) => {
  const percent = info.percent ?? 0;
  const Icon = percent >= 100 ? CheckCircle2 : percent > 0 ? AlertTriangle : XCircle;
  const iconColor = percent >= 100 ? 'text-emerald-500' : percent > 0 ? 'text-amber-500' : 'text-red-500';

  return (
    <button
      type="button"
      onClick={onClick}
      className="w-full flex items-center justify-between gap-3 px-3 py-2 rounded-md hover:bg-slate-50 text-left transition-colors"
      data-testid={`completion-section-${section}`}
    >
      <span className="flex items-center gap-2 min-w-0">
        <Icon className={`w-4 h-4 shrink-0 ${iconColor}`} />
        <span className="text-sm text-slate-700 truncate">{SECTION_LABELS[section] || section}</span>
      </span>
      <span className="flex items-center gap-2 shrink-0">
        {percent < 100 && (
          <span className="text-xs text-slate-400 hidden sm:inline">
            {section === 'assets' && info.kit_score ? info.kit_score : SECTION_HINTS[section]}
          </span>
        )}
        <span className="text-xs font-medium text-slate-500 w-9 text-right">{percent}%</span>
      </span>
    </button>
  );
};

const SECTION_ORDER = ['basic_details', 'photo', 'bank_details', 'referee', 'next_of_kin', 'contract', 'assets', 'documents'];

const ProfileCompletionWidget = ({ data, loading, onSectionClick }) => {
  const [expanded, setExpanded] = useState(false);

  if (loading) {
    return (
      <Card>
        <CardContent className="py-6 flex items-center justify-center">
          <Loader2 className="w-5 h-5 animate-spin text-slate-400" />
        </CardContent>
      </Card>
    );
  }

  if (!data) return null;

  const percent = data.overall_percent ?? 0;
  const colors = statusColors(percent);
  const radius = 34;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (Math.min(Math.max(percent, 0), 100) / 100) * circumference;

  return (
    <Card data-testid="profile-completion-widget">
      <CardContent className="py-5">
        <div className="flex items-center justify-between gap-4 flex-wrap">
          <div className="flex items-center gap-4">
            <div className="relative w-20 h-20 shrink-0">
              <svg width="80" height="80" viewBox="0 0 80 80" className="-rotate-90">
                <circle cx="40" cy="40" r={radius} fill="none" strokeWidth="7" className="stroke-slate-100" />
                <circle
                  cx="40" cy="40" r={radius} fill="none" strokeWidth="7"
                  stroke={colors.ring}
                  strokeDasharray={circumference}
                  strokeDashoffset={offset}
                  strokeLinecap="round"
                  style={{ transition: 'stroke-dashoffset 0.4s ease' }}
                />
              </svg>
              <div className="absolute inset-0 flex items-center justify-center">
                <span className={`text-lg font-bold ${colors.text}`}>{percent}%</span>
              </div>
            </div>
            <div>
              <p className="font-semibold text-slate-900">Profile Complete</p>
              <p className="text-sm text-slate-500">
                {percent >= 100 ? 'All sections complete' : `${SECTION_ORDER.filter((s) => (data.sections[s]?.percent ?? 0) < 100).length} section(s) need attention`}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-slate-900"
            data-testid="btn-toggle-completion-breakdown"
          >
            {expanded ? 'Hide breakdown' : 'Show breakdown'}
            {expanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
        </div>

        {expanded && (
          <div className="mt-4 pt-4 border-t border-slate-100 space-y-0.5">
            {SECTION_ORDER.map((section) => (
              <SectionRow
                key={section}
                section={section}
                info={data.sections[section] || { percent: 0 }}
                onClick={() => onSectionClick?.(SECTION_TAB_MAP[section])}
              />
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
};

export default ProfileCompletionWidget;
