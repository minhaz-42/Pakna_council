# Three.js optimizations — performance report

This change implements a set of optimizations to the Landing 3D scene to improve rendering performance and reduce CPU/GPU load.

Branch: `feat/three-optimizations`

## Summary of changes
- Lazy-load `LandingThreeScene` via React.lazy + Suspense
- Add low-power device heuristics (prefers-reduced-motion, deviceMemory, hardwareConcurrency)
- Replace TorusKnot geometry with an **instanced** set of orbiting spheres (InstancedMesh)
- Reduce particle counts and particle size on low-power devices
- Replace expensive lights with cheaper Hemisphere/Point lights and fewer light sources
- Expose in-page perf metrics for automated capture (`window.__PAKNA_THREE_PERF`)
- Add Playwright perf test: `tests/e2e/perf.spec.ts` that saves metrics to `frontend/test-results/perf`

## Measured metrics
- Baseline (before optimizations in this branch): avgFps = **31.5** (saved at `frontend/test-results/perf/baseline-1766924894050.json`)
- After optimizations (current branch): avgFps = **40.4** (saved at `frontend/test-results/perf/baseline-1766925795816.json`)

Improvement: ~28% increase in measured FPS during a 6s sampling window on the local test environment.

## How to reproduce
1. Checkout branch: `git checkout feat/three-optimizations`
2. Build: `cd frontend && npm run build`
3. Serve: `cd frontend && npm run preview -- --port 5173` (or use any static server to serve `frontend/dist`)
4. Run perf test: `cd frontend && npx playwright test tests/e2e/perf.spec.ts --reporter=list`
5. Check artifacts in `frontend/test-results/perf`

## Next steps
- Consider converting particle system to GPU-based particles (shader-based) for additional gains
- Add Progressive enhancement: allow user toggle to disable 3D scene to preserve resources
- Add CI perf check to prevent regressions (capture metrics as artifacts)


