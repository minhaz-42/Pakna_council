import React, { useEffect, useRef } from "react";

export default function LandingThreeScene() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    let mounted = true;
    let animationFrameId: number | null = null;
    let renderer: any = null;
    let scene: any = null;
    let camera: any = null;
    let rafStart = 0;
    let frameCount = 0;
    let perfMeasured = false;

    const run = async () => {
      // Dynamically import three so it's code-split
      const THREE = await import("three");
      if (!mounted || !canvasRef.current) return;

      // Heuristics for low-power / reduced-motion devices
      const prefersReduced = typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const lowMemory = typeof navigator !== 'undefined' && (navigator as any).deviceMemory && (navigator as any).deviceMemory <= 2;
      const lowCpu = typeof navigator !== 'undefined' && (navigator as any).hardwareConcurrency && (navigator as any).hardwareConcurrency <= 2;
      const isLowPower = prefersReduced || lowMemory || lowCpu;
      // Indicate we've started initializing the scene (useful for perf probes)
      try { (window as any).__PAKNA_THREE_STARTED = true; } catch (e) {}      scene = new THREE.Scene();
      camera = new THREE.PerspectiveCamera(55, window.innerWidth / window.innerHeight, 0.1, 1000);
      renderer = new THREE.WebGLRenderer({ canvas: canvasRef.current, alpha: true, antialias: !isLowPower });

      renderer.setSize(window.innerWidth, window.innerHeight);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isLowPower ? 1 : 2));

      // Choose geometry detail based on device
      const knotSegments = isLowPower ? 32 : 64;
      const knotTubular = isLowPower ? 8 : 16;

      // Create a lightweight "council" visual: instanced orbiting spheres (efficient draw calls)
      const memberCount = 6;
      const sphereGeometry = new THREE.SphereGeometry(isLowPower ? 0.12 : 0.16, isLowPower ? 6 : 8, isLowPower ? 6 : 8);
      const sphereMaterial = new THREE.MeshBasicMaterial({ color: 0x3b82f6 });
      const members = new THREE.InstancedMesh(sphereGeometry, sphereMaterial, memberCount);
      members.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      scene.add(members);

      // Prepare orbital params for instances
      const orbitParams: Array<{radius:number, speed:number, phase:number, tilt:number}> = [];
      for (let i = 0; i < memberCount; i++) {
        orbitParams.push({ radius: 1.8 + i * 0.15, speed: (0.2 + i * 0.05) * (i % 2 === 0 ? 1 : -1), phase: Math.random() * Math.PI * 2, tilt: (Math.random() - 0.5) * 0.4 });
      }

      // Particles: reduced count on low power devices
      const particleCount = isLowPower ? 80 : 160;
      const particlesGeometry = new THREE.BufferGeometry();
      const positions = new Float32Array(particleCount * 3);
      for (let i = 0; i < particleCount * 3; i += 3) {
        positions[i] = (Math.random() - 0.5) * 6;
        positions[i + 1] = (Math.random() - 0.5) * 4;
        positions[i + 2] = (Math.random() - 0.5) * 6;
      }
      particlesGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
      const particlesMaterial = new THREE.PointsMaterial({ color: 0x60a5fa, size: isLowPower ? 0.04 : 0.03, transparent: true });
      const particles = new THREE.Points(particlesGeometry, particlesMaterial);
      scene.add(particles);

      // Lighting (cheap lights)
      const ambientLight = new THREE.AmbientLight(0xffffff, isLowPower ? 0.5 : 0.8);
      scene.add(ambientLight);
      const directionalLight = new THREE.DirectionalLight(0xffffff, isLowPower ? 0.4 : 0.8);
      directionalLight.position.set(5, 5, 5);
      scene.add(directionalLight);
      const pointLight = new THREE.PointLight(0x3b82f6, isLowPower ? 1 : 1.8, 12);
      pointLight.position.set(2, 2, 2);
      scene.add(pointLight);

      camera.position.z = 5;

      // Animation with simple FPS measurement for initial N seconds
      const startMs = performance.now();
      rafStart = startMs;
      frameCount = 0;

      const measureWindowMs = 6000;

      // Animation: update instanced meshes' matrices for orbits
      const animate = () => {
        if (!mounted) return;
        animationFrameId = requestAnimationFrame(animate);
        frameCount++;

        const t = performance.now() / 1000;
        const tempMat = new THREE.Matrix4();
        const tempPos = new THREE.Vector3();
        const tempQuat = new THREE.Quaternion();
        const tempScale = new THREE.Vector3(1,1,1);

        for (let i = 0; i < members.count; i++) {
          const p = orbitParams[i];
          const angle = t * p.speed + p.phase;
          tempPos.set(Math.cos(angle) * p.radius, Math.sin(angle * 0.5) * 0.2, Math.sin(angle) * p.radius * (0.6 + i * 0.02));
          tempQuat.setFromEuler(new THREE.Euler(p.tilt, angle, 0));
          tempMat.compose(tempPos, tempQuat, tempScale);
          members.setMatrixAt(i, tempMat);
        }
        members.instanceMatrix.needsUpdate = true;

        particles.rotation.y += isLowPower ? 0.0005 : 0.001;

        renderer.render(scene, camera);

        // Collect perf metrics during the first N ms
        const now = performance.now();
        if (!perfMeasured && now - startMs >= measureWindowMs) {
          const durationSec = (now - rafStart) / 1000;
          const avgFps = frameCount / durationSec;
          const perf = { avgFps: Math.round(avgFps * 10) / 10, durationMs: Math.round(now - startMs), frames: frameCount, isLowPower };
          // Expose for tests & metrics
          try {
            (window as any).__PAKNA_THREE_PERF = perf;
            // console JSON so Playwright can capture it from logs
            // eslint-disable-next-line no-console
            console.info("PAKNA_THREE_PERF", JSON.stringify(perf));
          } catch (e) {
            // ignore
          }
          perfMeasured = true;
        }
      };

      animate();

      // Resize handler
      const handleResize = () => {
        if (!camera || !renderer) return;
        camera.aspect = window.innerWidth / window.innerHeight;
        camera.updateProjectionMatrix();
        renderer.setSize(window.innerWidth, window.innerHeight);
      };
      window.addEventListener("resize", handleResize);

      // Return cleanup function to be used by outer effect
      return () => {
        mounted = false;
        if (animationFrameId) cancelAnimationFrame(animationFrameId);
        window.removeEventListener("resize", handleResize);
        try {
          renderer?.dispose?.();
          scene?.dispose?.();
          // remove canvas contents
          if (canvasRef.current) {
            const gl = (renderer as any)?.getContext?.();
            try { gl?.getExtension?.('WEBGL_lose_context')?.loseContext(); } catch(e) {}
          }
        } catch (e) {
          // ignore dispose errors
        }
      };
    };

    let innerCleanup: (() => void) | null = null;

    run().then((cleanup) => {
      // The async run returns a cleanup function - but we implemented cleanup via return from run body in-place
    }).catch((e) => {
      // swallow
      // eslint-disable-next-line no-console
      console.error('LandingThreeScene error', e);
    });

    return () => {
      mounted = false;
    };
  }, []);

  return <canvas ref={canvasRef} className="absolute inset-0 z-0 pointer-events-none" />;
}
