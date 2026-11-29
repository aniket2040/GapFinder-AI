import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Sidebar from '../components/Sidebar';
import { API } from '../lib/api';
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

export default function ProgressDashboard() {
  const token = localStorage.getItem('token');
  const navigate = useNavigate();
  const [data, setData] = useState<any>({ attempts: [], topic_deltas: [] });
  useEffect(() => {
    fetch(`${API}/analytics/progress`, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.ok ? r.json() : data).then(setData);
  }, []);
  return (
    <div className="app-layout-container"><Sidebar />
      <main className="app-main-content">
        <h1>Progress by Attempt</h1>
        <button className="btn btn-primary" onClick={() => navigate('/diagnostic', { state: { mode: 'retest' } })}>Take Adaptive Re-Test</button>
        <div style={{ height: 280, border: '1px solid var(--glass-border)', borderRadius: 12, padding: 12 }}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={(data.attempts || []).map((attempt: any) => ({
              attempt: `Attempt ${attempt.attempt_number}`,
              score: Math.round(attempt.overall_score * 100),
            }))}>
              <XAxis dataKey="attempt" />
              <YAxis domain={[0, 100]} />
              <Tooltip />
              <Line type="monotone" dataKey="score" stroke="#b8943a" strokeWidth={3} />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          {(data.attempts || []).map((a: any) => <div key={a.attempt_number} style={{ border: '1px solid var(--glass-border)', borderRadius: 12, padding: 16 }}>Attempt {a.attempt_number}<h2>{Math.round(a.overall_score * 100)}%</h2></div>)}
        </div>
        <table style={{ width: '100%', marginTop: 20, borderCollapse: 'collapse' }}>
          <thead><tr><th align="left">Topic</th><th>Before</th><th>Latest</th><th>Change</th></tr></thead>
          <tbody>{(data.topic_deltas || []).map((row: any) =>
            <tr key={row.topic_id}><td>{row.topic_name}</td><td align="center">{Math.round(row.first * 100)}%</td><td align="center">{Math.round(row.latest * 100)}%</td><td align="center">{row.delta >= 0 ? '+' : ''}{Math.round(row.delta * 100)}%</td></tr>
          )}</tbody>
        </table>
      </main>
    </div>
  );
}
