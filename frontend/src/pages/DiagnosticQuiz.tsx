import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import Sidebar from '../components/Sidebar';
import { API } from '../lib/api';

export default function DiagnosticQuiz() {
  const token = localStorage.getItem('token');
  const navigate = useNavigate();
  const location = useLocation();
  const mode = (location.state as any)?.mode === 'retest' ? 'retest' : 'diagnostic';
  const [questions, setQuestions] = useState<any[]>([]);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [index, setIndex] = useState(0);
  const [trace, setTrace] = useState(false);
  const [review, setReview] = useState<any[] | null>(null);
  const [submitError, setSubmitError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    fetch(`${API}/gapfinder/quiz/generate`, { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ mode }) })
      .then(r => r.ok ? r.json() : { questions: [] }).then(d => setQuestions(d.questions || []));
  }, [mode, token]);

  const submit = async () => {
    if (questions.length === 0 || questions.some((_, i) => !answers[i])) return;
    setSubmitError('');
    setSubmitting(true);
    const responses = questions.map((q, i) => ({
      topic_id: q.topic_id,
      question_text: q.question,
      selected_option: answers[i],
      correct_option: q.correct_option,
      explanation: q.explanation,
      cited_chunk_id: q.chunk_id,
    }));
    try {
      const res = await fetch(`${API}/gapfinder/quiz/submit`, { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ mode, responses }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Unable to submit quiz.');
      setReview(data.review || []);
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : 'Unable to submit quiz.');
    } finally {
      setSubmitting(false);
    }
  };
  const q = questions[index];
  return (
    <div className="app-layout-container"><Sidebar />
      <main className="app-main-content">
        <h1>{mode === 'retest' ? 'Adaptive Re-Test' : 'Diagnostic Quiz'}</h1>
        {review !== null ? <section aria-label="Question review">
          <h2>Question Review</h2>
          {review.map((item, reviewIndex) => (
            <details key={`${item.topic_id}-${reviewIndex}`} style={{ margin: '12px 0', padding: 12, border: '1px solid var(--glass-border)', borderRadius: 12 }}>
              <summary>{item.is_correct ? 'Correct' : 'Needs review'} · {item.topic_name} · Question {reviewIndex + 1}</summary>
              <p>{item.question_text}</p>
              <p>Your answer: {item.selected_option} · Correct answer: {item.correct_option}</p>
              <p>{item.explanation}</p>
              <p>{item.citation.source_file} — p. {item.citation.page_number}, {item.citation.section_title}</p>
              <blockquote>{item.quoted_snippet}</blockquote>
            </details>
          ))}
          <button className="btn btn-primary" onClick={() => navigate('/gap-report')}>View Gap Diagnosis</button>
        </section> : q ? <>
          <p>{index + 1} / {questions.length} · {q.topic_name}</p>
          <div style={{ height: 8, background: '#eee', borderRadius: 8 }}><div style={{ height: 8, width: `${((index + 1) / questions.length) * 100}%`, background: '#b8943a', borderRadius: 8 }} /></div>
          <h2>{q.question}</h2>
          {Object.entries(q.options || {}).map(([letter, text]) =>
            <button key={letter} onClick={() => setAnswers(a => ({ ...a, [index]: letter }))} style={{ display: 'block', width: '100%', margin: '8px 0', padding: 12, borderRadius: 10, border: answers[index] === letter ? '2px solid #b8943a' : '1px solid #ddd' }}>{letter}. {String(text)}</button>
          )}
          {q.citation && <span style={{ display: 'inline-block', padding: 8, background: '#eef6ff', borderRadius: 8 }}>{q.citation.source_file} — p. {q.citation.page_number}, {q.citation.section_title}</span>}
          <div style={{ marginTop: 16, display: 'flex', gap: 8 }}>
            {index > 0 && <button className="btn" onClick={() => setIndex(index - 1)}>Previous</button>}
            {index + 1 < questions.length ? <button className="btn btn-primary" onClick={() => setIndex(index + 1)}>Next</button> : <button className="btn btn-primary" disabled={submitting || questions.some((_, i) => !answers[i])} onClick={submit}>{submitting ? 'Submitting…' : mode === 'retest' ? 'Submit Re-Test' : 'Submit Diagnosis'}</button>}
            <button className="btn" onClick={() => setTrace(!trace)}>Inspect RAG Pipeline</button>
          </div>
          {trace && <pre style={{ whiteSpace: 'pre-wrap', background: '#111827', color: '#fff', padding: 16, borderRadius: 12 }}>{JSON.stringify(q.rag_trace, null, 2)}</pre>}
          {submitError && <p role="alert">{submitError}</p>}
        </> : <p>Generate a syllabus and topic map first, or seed the demo.</p>}
      </main>
    </div>
  );
}
