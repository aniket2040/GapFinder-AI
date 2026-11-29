import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FileText, Upload, Layers } from 'lucide-react';
import Sidebar from '../components/Sidebar';
import { API } from '../lib/api';

const cards = [
  { type: 'syllabus', label: 'Syllabus', icon: FileText, color: '#3b82f6' },
  { type: 'notes', label: 'Textbook / Notes', icon: Layers, color: '#16a34a' },
  { type: 'past_paper', label: 'Past Question Papers', icon: Upload, color: '#b45309' },
] as const;

export default function UploadHub() {
  const token = localStorage.getItem('token');
  const navigate = useNavigate();
  const inputRefs = useRef<Record<string, HTMLInputElement | null>>({});
  const [docs, setDocs] = useState<any[]>([]);
  const [message, setMessage] = useState('');

  const load = async () => {
    const res = await fetch(`${API}/documents/`, { headers: { Authorization: `Bearer ${token}` } });
    if (res.ok) setDocs(await res.json());
  };
  useEffect(() => { load(); }, []);

  const upload = async (docType: string, file: File) => {
    const form = new FormData();
    form.append('doc_type', docType);
    form.append('file', file);
    const res = await fetch(`${API}/documents/upload`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      body: form,
    });
    if (res.ok) { setMessage(`${file.name} uploaded`); load(); }
    else setMessage((await res.json()).detail || 'Upload failed');
  };

  const buildMap = async () => {
    setMessage('Building topic map and citation index...');
    await fetch(`${API}/gapfinder/index`, { method: 'POST', headers: { Authorization: `Bearer ${token}` } });
    const syllabus = await fetch(`${API}/syllabus/parse`, { method: 'POST', headers: { Authorization: `Bearer ${token}` } });
    const pyq = await fetch(`${API}/pyq/map`, { method: 'POST', headers: { Authorization: `Bearer ${token}` } });
    setMessage(syllabus.ok && pyq.ok ? 'Topic map and PYQ index ready' : 'Index built; add all three document types for full results');
  };

  return (
    <div className="app-layout-container">
      <Sidebar />
      <main className="app-main-content" style={{ display: 'grid', gap: 20 }}>
        <header><p>Study Pack</p><h1>Upload & Index Your Materials</h1></header>
        {message && <div style={{ padding: 12, border: '1px solid #ddd', borderRadius: 12 }}>{message}</div>}
        <section style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(220px,1fr))', gap: 16 }}>
          {cards.map(card => {
            const Icon = card.icon;
            const matches = docs.filter(doc => doc.doc_type === card.type);
            return (
              <div key={card.type} style={{ border: '1px solid var(--glass-border)', borderRadius: 16, padding: 20 }}>
                <Icon color={card.color} />
                <h3>{card.label}</h3>
                {matches.map(doc => <p key={doc.id}>{doc.original_name} · {doc.page_count || 0} pages · {doc.chunk_count || 0} chunks</p>)}
                <input ref={node => { inputRefs.current[card.type] = node; }} type="file" accept=".pdf,.txt" hidden onChange={e => e.target.files?.[0] && upload(card.type, e.target.files[0])} />
                <button className="btn btn-primary" onClick={() => inputRefs.current[card.type]?.click()}>Choose File</button>
              </div>
            );
          })}
        </section>
        <button className="btn btn-primary" onClick={buildMap}>Build Topic Map & Index</button>
        <button className="btn" onClick={() => navigate('/topic-map')}>Open Topic Map</button>
      </main>
    </div>
  );
}
