import { BrowserRouter, Routes, Route } from 'react-router-dom';
import LandingPage from './pages/Landing';
import LoginPage from './pages/Login';
import RegisterPage from './pages/Register';
import UploadHub from './pages/UploadHub';
import TopicMap from './pages/TopicMap';
import DiagnosticQuiz from './pages/DiagnosticQuiz';
import GapReport from './pages/GapReport';
import RevisionPlan from './pages/RevisionPlan';
import ExplainTopic from './pages/ExplainTopic';
import ProgressDashboard from './pages/ProgressDashboard';
import { InstallPWA } from './components/InstallPWA';
import AuthGuard from './components/AuthGuard';

function App() {
  return (
    <>
      <BrowserRouter>
        <Routes>
          {/* Public routes */}
          <Route path="/"        element={<LandingPage />} />
          <Route path="/login"   element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />

          {/* Protected routes — redirect to /login if no token */}
          <Route path="/dashboard" element={<AuthGuard><ProgressDashboard /></AuthGuard>} />
          <Route path="/upload" element={<AuthGuard><UploadHub /></AuthGuard>} />
          <Route path="/topic-map" element={<AuthGuard><TopicMap /></AuthGuard>} />
          <Route path="/diagnostic" element={<AuthGuard><DiagnosticQuiz /></AuthGuard>} />
          <Route path="/gap-report" element={<AuthGuard><GapReport /></AuthGuard>} />
          <Route path="/revision-plan" element={<AuthGuard><RevisionPlan /></AuthGuard>} />
          <Route path="/explain" element={<AuthGuard><ExplainTopic /></AuthGuard>} />
          <Route path="/progress" element={<AuthGuard><ProgressDashboard /></AuthGuard>} />
        </Routes>
      </BrowserRouter>
      {/* Global PWA Install Banner & iOS Modal Manager */}
      <InstallPWA />
    </>
  );
}

export default App;
