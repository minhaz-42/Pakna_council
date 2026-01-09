

import { VisionAnalyzer } from "../components/VisionAnalyzer";
import { useCouncilStore } from "../store/councilStore";


export function VisionAnalysisPage() {
  const setView = useCouncilStore((s) => s.setView);
  return (
    <div className="h-full w-full overflow-auto bg-council-bg">
      <div className="mx-auto max-w-4xl px-6 py-8">
        {/* Top Bar with Back Button */}
        <div className="flex items-center mb-8">
          <button
            className="mr-4 px-3 py-1 rounded-lg bg-council-blue text-white font-bold shadow hover:bg-council-green transition-colors focus:outline-none focus:ring-2 focus:ring-council-blue"
            onClick={() => setView("chat")}
          >
            ← Back
          </button>
          <h1 className="text-4xl font-extrabold text-council-blue flex items-center gap-2">
            <svg className="w-8 h-8 text-council-blue" fill="none" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="2" /><path d="M8 12l2 2 4-4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
            Computer Vision Pipeline
          </h1>
        </div>
        <section className="mb-10">
          <p className="text-council-muted mb-6 text-lg max-w-2xl">
            Analyze videos with CNN-based object detection, motion detection, and generate enhanced videos. Upload a video or capture from webcam, configure analysis, and view results in real time.
          </p>
        </section>
        <VisionAnalyzer />
      </div>
    </div>
  );
}
