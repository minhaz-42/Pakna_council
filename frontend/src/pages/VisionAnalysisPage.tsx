import React from "react";
import { VisionAnalyzer } from "../components/VisionAnalyzer";

export function VisionAnalysisPage() {
  return (
    <div className="h-full w-full overflow-auto bg-council-bg">
      <div className="mx-auto max-w-4xl px-6 py-8">
        <h1 className="text-3xl font-bold mb-2">Computer Vision Pipeline</h1>
        <p className="text-council-muted mb-6">
          Analyze videos with CNN-based object detection, motion detection, and generate enhanced videos.
        </p>
        <VisionAnalyzer />
      </div>
    </div>
  );
}
