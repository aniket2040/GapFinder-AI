import { useLocation } from 'react-router-dom';
import { useEffect, useState } from 'react';
import Sidebar from '../components/Sidebar';
import { API } from '../lib/api';

export default function ExplainTopic() {
  const token = localStorage.getItem('token');
  const location = useLocation();
  const initial = (location.state || {}) as any;
  const [topicId, setTopicId] = useState(initial.topicId || '');
  const [topicName, setTopicName] = useState(initial.topicName || '');
  const [question, setQuestion] = useState(initial.topicName ? `Explain ${initial.topicName} clearly` : '');
  const [result, setResult] = useState<any>(null);
  const [topics, setTopics] = useState<any[]>([]);
  const [openCitation, setOpenCitation] = useState<string | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    fetch(`${API}/topics/map`, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.ok ? r.json() : { topics: [] }).then(d => setTopics(d.topics || []));
  }, []);
  const ask = async () => {
    setError('');
    try {
      const res = await fetch(`${API}/gapfinder/explain`, { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ topic_id: topicId, topic_name: topicName, question }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Unable to explain this topic.');
      setResult(data);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to explain this topic.');
    }
  };
  return (
    <div className="app-layout-container"><Sidebar />
      <main className="app-main-content">
        <h1>Explain This Topic</h1>
        <select value={topicId} onChange={e => { const t = topics.find(x => x.id === e.target.value); setTopicId(e.target.value); setTopicName(t?.name || ''); }}>
          <option value="">Select topic</option>{topics.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
        <textarea value={question} onChange={e => setQuestion(e.target.value)} style={{ width: '100%', minHeight: 100, marginTop: 12 }} />
        <button className="btn btn-primary" onClick={ask}>Explain from my notes</button>
        {error && <p role="alert">{error}</p>}
        {result?.abstained && <div style={{ marginTop: 16, padding: 14, background: '#fffbeb', border: '1px solid #f59e0b', borderRadius: 12 }}>Not covered in your uploaded material.</div>}
        {result && !result.abstained && <>
          <p style={{ marginTop: 16 }}>{result.answer}</p>
          {(result.citations || []).map((c: any) => <div key={c.chunk_id} style={{ margin: 4 }}>
            <button type="button" aria-expanded={openCitation === c.chunk_id} onClick={() => setOpenCitation(openCitation === c.chunk_id ? null : c.chunk_id)} style={{ padding: 8, background: '#eef6ff', border: '1px solid #bfdbfe', borderRadius: 8, cursor: 'pointer' }}>[{c.source_file}, p. {c.page_number}]</button>
            {openCitation === c.chunk_id && <div role="dialog" aria-label={`Citation from ${c.source_file}`} style={{ marginTop: 6, padding: 12, border: '1px solid #bfdbfe', borderRadius: 8 }}>
              <b>{c.section_title}</b><p>{c.text}</p>
            </div>}
          </div>)}
          <details style={{ marginTop: 12 }}><summary>Inspect RAG Pipeline</summary><pre>{JSON.stringify(result.rag_trace, null, 2)}</pre></details>
        </>}
      </main>
    </div>
  );
}
