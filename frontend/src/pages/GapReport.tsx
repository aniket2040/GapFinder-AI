import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Sidebar from '../components/Sidebar';
import { API } from '../lib/api';

export default function GapReport() {
  const token = localStorage.getItem('token');
  const navigate = useNavigate();
  const [report, setReport] = useState<any>({ bands: { weak: [], medium: [], strong: [] } });
  useEffect(() => {
    fetch(`${API}/gap-report`, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.ok ? r.json() : report).then(setReport);
  }, []);
  const groups = [
    ['weak', '🔴 Weak · Needs Serious Work', '#dc2626'],
    ['medium', '🟡 Medium · Partly Understood', '#d97706'],
    ['strong', '🟢 Strong · Exam Ready', '#16a34a'],
  ] as const;
  return (
    <div className="app-layout-container"><Sidebar />
      <main className="app-main-content">
        <h1>Diagnosis, Not Just a Score</h1>
        {groups.map(([key, title, color]) => (
          <section key={key}>
            <h2 style={{ color }}>{title}</h2>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(260px,1fr))', gap: 12 }}>
              {(report.bands?.[key] || []).map((topic: any) => (
                <article key={topic.topic_id} style={{ border: `1px solid ${color}`, borderRadius: 14, padding: 16 }}>
                  <h3>{topic.topic_name}</h3>
                  <p>Mastery: {Math.round(topic.accuracy * 100)}% · Exam weight {topic.exam_weight}</p>
                  <p>{topic.diagnostic_reason}</p>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button className="btn" onClick={() => navigate('/explain', { state: { topicId: topic.topic_id, topicName: topic.topic_name } })}>Explain This Topic</button>
                    {key !== 'strong' && <button className="btn btn-primary" onClick={() => navigate('/diagnostic', { state: { mode: 'retest' } })}>Re-Test Weak Topics</button>}
                  </div>
                </article>
              ))}
            </div>
          </section>
        ))}
      </main>
    </div>
  );
}
