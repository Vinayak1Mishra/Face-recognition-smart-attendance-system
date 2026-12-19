import { useEffect } from 'react';

export const Badge = ({ tone = 'muted', children }) => <span className={`badge ${tone}`}>{children}</span>;

export const STATUS_TONE = { present: 'good', late: 'warn', absent: 'bad', excused: 'info', waiting: 'muted' };
export const StatusBadge = ({ status }) => <Badge tone={STATUS_TONE[status] || 'muted'}>{status}</Badge>;

export function Stat({ label, value, sub, tone }) {
  return (
    <div className={`card stat ${tone || ''}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

export function Modal({ title, onClose, wide, children }) {
  useEffect(() => {
    const k = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [onClose]);
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? 'wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head"><h3>{title}</h3><button className="btn ghost sm" onClick={onClose} aria-label="Close">✕</button></div>
        {children}
      </div>
    </div>
  );
}

export const Spinner = ({ text = 'Loading…' }) => <div className="muted pad">{text}</div>;
export const ErrorBox = ({ error }) => (error ? <div className="alert bad" role="alert">{error}</div> : null);
export const Empty = ({ children }) => <div className="empty">{children}</div>;
