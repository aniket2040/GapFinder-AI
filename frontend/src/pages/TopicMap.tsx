import { useEffect, useState } from 'react';
import Sidebar from '../components/Sidebar';
import { API } from '../lib/api';

interface TopicNodeData {
  id: string;
  name: string;
  level: number;
  pyq_frequency: number;
  exam_weight: number;
  note_chunk_count: number;
  mastery_status: string;
  children: TopicNodeData[];
}

function TopicNode({ topic }: { topic: TopicNodeData }) {
  return (
    <div style={{ marginLeft: topic.level > 1 ? 22 : 0 }}>
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 12,
        flexWrap: 'wrap',
        border: '1px solid var(--glass-border)',
        borderRadius: 12,
        padding: 14,
        marginBottom: 8,
      }}>
        <strong>{topic.name}</strong>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', fontSize: 13 }}>
          {topic.pyq_frequency >= 5 && <b style={{ color: '#b45309' }}>High Yield · Asked {topic.pyq_frequency}×</b>}
          <span>PYQs: {topic.pyq_frequency}</span>
          <span>Weight: {topic.exam_weight.toFixed(2)}</span>
          <span>Notes: {topic.note_chunk_count}</span>
          <span>{topic.mastery_status}</span>
        </div>
      </div>
      {topic.children.map(child => <TopicNode key={child.id} topic={child} />)}
    </div>
  );
}

export default function TopicMap() {
  const token = localStorage.getItem('token');
  const [topics, setTopics] = useState<TopicNodeData[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    fetch(`${API}/topics/map`, { headers: { Authorization: `Bearer ${token}` } })
      .then(async response => {
        if (!response.ok) throw new Error('Unable to load topic map');
        return response.json();
      })
      .then(data => setTopics(data.tree || []))
      .catch(() => setError('Could not load topic map. Upload and index a syllabus first.'));
  }, [token]);
  return (
    <div className="app-layout-container"><Sidebar />
      <main className="app-main-content">
        <h1>Topic Map & Exam Weight</h1>
        {error && <p role="alert">{error}</p>}
        {!error && topics.length === 0 && <p>Upload and index a syllabus to build your topic map.</p>}
        <div style={{ display: 'grid', gap: 2 }}>
          {topics.map(topic => <TopicNode key={topic.id} topic={topic} />)}
        </div>
      </main>
    </div>
  );
}
