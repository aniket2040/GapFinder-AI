import { useEffect, useState } from 'react';
import Sidebar from '../components/Sidebar';
import { API } from '../lib/api';

export default function RevisionPlan() {
  const token = localStorage.getItem('token');
  const [days, setDays] = useState(5);
  const [hours, setHours] = useState(2);
  const [plan, setPlan] = useState<any>(null);
  const [completed, setCompleted] = useState<Record<string, boolean>>({});
  const [error, setError] = useState('');
  const load = () => fetch(`${API}/revision-plan`, { headers: { Authorization: `Bearer ${token}` } })
    .then(async r => {
      if (!r.ok) throw new Error('Unable to load your revision plan.');
      const data = await r.json();
      setPlan(data);
      setDays(data.available_days);
      setHours(data.hours_per_day);
    })
    .catch(reason => setError(reason instanceof Error ? reason.message : 'Unable to load your revision plan.'));
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (!plan?.version) return;
    const key = `gapfinder-plan-v${plan.version}`;
    try {
      setCompleted(JSON.parse(localStorage.getItem(key) || '{}'));
    } catch {
      setCompleted({});
    }
  }, [plan?.version]);
  const regenerate = async () => {
    setError('');
    try {
      const res = await fetch(`${API}/gapfinder/revision-plan`, { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ available_days: days, hours_per_day: hours }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Unable to regenerate your revision plan.');
      setPlan(data);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to regenerate your revision plan.');
    }
  };
  const toggleCompleted = (taskKey: string) => {
    setCompleted(previous => {
      const updated = { ...previous, [taskKey]: !previous[taskKey] };
      localStorage.setItem(`gapfinder-plan-v${plan.version}`, JSON.stringify(updated));
      return updated;
    });
  };
  return (
    <div className="app-layout-container"><Sidebar />
      <main className="app-main-content">
        <h1>Time-Budgeted Revision Plan</h1>
        {plan?.auto_updated
          ? <div role="status" style={{ padding: 14, borderRadius: 12, background: '#fff7ed', border: '1px solid #fdba74' }}><b>Plan Auto-Updated · v{plan.version}</b><p>{plan.change_summary}</p></div>
          : plan?.change_summary && <p>Plan v{plan.version} · {plan.change_summary}</p>}
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <label>Days <input type="number" min="1" value={days} onChange={e => setDays(Number(e.target.value))} /></label>
          <label>Hours / Day <input type="number" min="0.5" step="0.5" value={hours} onChange={e => setHours(Number(e.target.value))} /></label>
          <button className="btn btn-primary" onClick={regenerate}>Regenerate</button>
        </div>
        {error && <p role="alert">{error}</p>}
        <div style={{ display: 'grid', gap: 12 }}>
          {(plan?.plan?.days || []).map((day: any) => (
            <section key={day.day} style={{ border: '1px solid var(--glass-border)', borderRadius: 14, padding: 16 }}>
              <h3>Day {day.day} · {day.hours} hours</h3>
              {(day.topics || []).map((topic: any) => {
                const taskKey = `${day.day}:${topic.topic_id}`;
                return <article key={taskKey} style={{ padding: 12, margin: '8px 0', border: '1px solid var(--glass-border)', borderRadius: 10 }}>
                  <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <input type="checkbox" checked={Boolean(completed[taskKey])} onChange={() => toggleCompleted(taskKey)} />
                    <b>{topic.topic_name}</b> · {topic.status} · {topic.allocated_hours} hrs
                  </label>
                  {topic.source_refs?.length
                    ? <ul>{topic.source_refs.map((source: any, i: number) => <li key={`${source.source_file}-${source.page_number}-${i}`}>{source.source_file} — p. {source.page_number}{source.section_title ? ` · ${source.section_title}` : ''}</li>)}</ul>
                    : <p>No topic-linked notes pages are indexed yet.</p>}
                </article>;
              })}
            </section>
          ))}
        </div>
      </main>
    </div>
  );
}
