import React from "react";
import { VisionAnalyzer } from "../components/VisionAnalyzer";

export function VisionAnalysisPage() {
  return (
    <div className="h-full w-full overflow-auto bg-council-bg">
      <div className="container mx-auto">
        <div className="py-8">
          <h1 className="text-3xl font-bold mb-2">Computer Vision Pipeline</h1>
          <p className="text-council-muted mb-8">
            Analyze videos with CNN-based object detection, motion detection, and generate enhanced videos.
          </p>
          <VisionAnalyzer />
        </div>
      </div>
    </div>
  );
}
