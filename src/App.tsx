import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import CommandCenter from '@/pages/CommandCenter'
import ResearchWorkspace from '@/pages/ResearchWorkspace'
import SourceIntelligence from '@/pages/SourceIntelligence'
import SourceIntegration from '@/pages/SourceIntegration'
import CrossSourceAnalysis from '@/pages/CrossSourceAnalysis'
import EvidenceStressTest from '@/pages/EvidenceStressTest'
import AnalysisRun from '@/pages/AnalysisRun'
import IntelligenceCanvas from '@/pages/IntelligenceCanvas'
import CompetitiveLandscape from '@/pages/CompetitiveLandscape'
import EvidenceReview from '@/pages/EvidenceReview'
import ExecutiveBrief from '@/pages/ExecutiveBrief'
import Evaluation from '@/pages/Evaluation'
import Launchpad from '@/pages/Launchpad'
import Library from '@/pages/Library'
import CombineAnalyses from '@/pages/CombineAnalyses'

/** Every visit to the Launchpad (including "New analysis") starts from a clean form; saved work is untouched. */
function FreshLaunchpad() {
  return <Launchpad key={useLocation().key} />
}

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        {/* Research Launchpad, then Source Integration → Cross-Source Analysis → Intelligence Brief, and the Intelligence Library. */}
        <Route index element={<FreshLaunchpad />} />
        <Route path="sources" element={<SourceIntegration />} />
        <Route path="analysis" element={<CrossSourceAnalysis />} />
        <Route path="analysis/stress-test" element={<EvidenceStressTest />} />
        <Route path="brief" element={<ExecutiveBrief />} />
        <Route path="library" element={<Library />} />
        <Route path="combine" element={<CombineAnalyses />} />
        {/* Progress of a started analysis, then its completion screen. Read-only: never starts a run. */}
        <Route path="run" element={<AnalysisRun />} />
        <Route path="run/:runId" element={<AnalysisRun />} />
        <Route path="new" element={<Navigate to="/" replace />} />
        {/* Supporting tools, outside the primary navigation. */}
        <Route path="evidence" element={<EvidenceReview />} />
        <Route path="command-center" element={<CommandCenter />} />
        <Route path="canvas" element={<IntelligenceCanvas />} />
        <Route path="synthesis" element={<Navigate to="/canvas" replace />} />
        <Route path="landscape" element={<CompetitiveLandscape />} />
        <Route path="source-catalogue" element={<SourceIntelligence />} />
        <Route path="workspace" element={<ResearchWorkspace />} />
        <Route path="evaluation" element={<Evaluation />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
