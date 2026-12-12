import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { OverviewPage } from './pages/OverviewPage'
import { AgentsPage } from './pages/AgentsPage'
import { AgentFormPage } from './pages/AgentFormPage'
import { AgentDetailPage } from './pages/AgentDetailPage'
import { RunExecutePage } from './pages/RunExecutePage'
import { RunMonitorPage } from './pages/RunMonitorPage'
import { RunDetailsPage } from './pages/RunDetailsPage'
import { EvaluationLabPage } from './pages/EvaluationLabPage'
import { CompareAgentsPage } from './pages/CompareAgentsPage'
import { AnalyticsPage } from './pages/AnalyticsPage'

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/agents" element={<AgentsPage />} />
        <Route path="/agents/new" element={<AgentFormPage />} />
        <Route path="/agents/:agentId" element={<AgentDetailPage />} />
        <Route path="/agents/:agentId/edit" element={<AgentFormPage />} />
        <Route path="/execute" element={<RunExecutePage />} />
        <Route path="/runs" element={<RunMonitorPage />} />
        <Route path="/runs/:runId" element={<RunDetailsPage />} />
        <Route path="/evaluations" element={<EvaluationLabPage />} />
        <Route path="/compare" element={<CompareAgentsPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}

export default App
