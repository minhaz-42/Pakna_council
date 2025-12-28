import { useCouncilStore } from "../store/councilStore";
import React, { Suspense, lazy } from "react";

const LandingThreeScene = lazy(() => import("../components/LandingThreeScene"));

export function LandingPage() {
  const { setView } = useCouncilStore();

  return (
    <div className="relative min-h-screen overflow-hidden bg-gradient-to-b from-black via-black to-gray-900">
      {/* 3D Canvas Background (lazy-loaded for performance) */}
      <Suspense fallback={<div aria-hidden className="absolute inset-0 z-0 bg-gradient-to-br from-black via-gray-900 to-black"/>}>
        <LandingThreeScene />
      </Suspense>

      {/* Animated Gradient Orbs */}
      <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-council-blue/20 rounded-full blur-3xl animate-pulse" />
      <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-purple-500/10 rounded-full blur-3xl animate-pulse delay-1000" />

      {/* Content */}
      <div className="relative z-10 flex flex-col items-center justify-center min-h-screen px-6 py-16">
        <div className="max-w-6xl w-full">
          {/* Header */}
          <div className="text-center mb-16">
            <div className="inline-block mb-6">
              <div className="relative">
                <div className="absolute inset-0 bg-gradient-to-r from-council-blue to-purple-500 blur-xl opacity-50" />
                <h1 className="relative text-6xl md:text-7xl font-bold bg-gradient-to-r from-white via-blue-100 to-white bg-clip-text text-transparent">
                  Pakna Council
                </h1>
              </div>
              <div className="h-1 w-32 mx-auto mt-4 bg-gradient-to-r from-council-blue to-purple-500 rounded-full" />
            </div>

            <p className="mt-8 text-xl md:text-2xl text-gray-300 max-w-3xl mx-auto leading-relaxed">
              Pakna Council helps you reason confidently — combine symbolic math checks, visual understanding, and multi-model deliberation in a local-first environment.
              <br />
              <span className="text-lg text-gray-400 mt-2 block">All processing happens locally on your machine — private by design.</span>
            </p>

            {/* CTA Buttons */}
            <div className="mt-12 flex flex-col sm:flex-row items-center justify-center gap-6">
              <button
                onClick={() => setView("login")}
                aria-label="Start a private session - login"
                className="group relative px-8 py-4 text-lg font-semibold rounded-xl bg-gradient-to-r from-council-blue to-purple-600 text-white transform transition-all duration-300 hover:scale-105 hover:shadow-2xl hover:shadow-council-blue/50 active:scale-95 focus:outline-none focus:ring-2 focus:ring-council-blue/40"
              >
                <div className="absolute inset-0 bg-gradient-to-r from-council-blue to-purple-600 rounded-xl blur group-hover:blur-md transition-all duration-300" />
                <span className="relative flex items-center gap-2">
                  Start Session
                  <svg className="w-5 h-5 group-hover:translate-x-1 transition-transform" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
                  </svg>
                </span>
              </button>

              <button
                onClick={() => setView("register")}
                aria-label="Create a new council account - register"
                className="group px-8 py-4 text-lg font-semibold rounded-xl border-2 border-council-border bg-black/30 backdrop-blur-sm text-white hover:bg-black/50 hover:border-council-blue transition-all duration-300 transform hover:scale-105 focus:outline-none focus:ring-2 focus:ring-council-blue/30"
              >
                <span className="flex items-center gap-2">
                  Create Account
                  <svg className="w-5 h-5 group-hover:rotate-180 transition-transform" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 6v6m0 0v6m0-6h6m-6 0H6" />
                  </svg>
                </span>
              </button>
            </div>
          </div>

          {/* Feature Cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 max-w-6xl mx-auto" role="list" aria-label="Core features">
            {[
              {
                title: "Vision Reasoning",
                description: "Upload images and ask factual questions about what you see.",
                detail: "Object detection, descriptions, and region-based Q&A.",
                icon: "👁️",
                gradient: "from-blue-500/20 to-cyan-500/20",
                borderColor: "border-blue-500/30"
              },
              {
                title: "Math Verifier",
                description: "Get verified answers with confidence scores powered by SymPy.",
                detail: "Symbolic checks and numeric validation explain correctness.",
                icon: "🧮",
                gradient: "from-purple-500/20 to-pink-500/20",
                borderColor: "border-purple-500/30"
              },
              {
                title: "Local-first",
                description: "Models run locally via Ollama; data doesn't leave your machine.",
                detail: "No external calls — maintain full control and privacy.",
                icon: "🔒",
                gradient: "from-green-500/20 to-emerald-500/20",
                borderColor: "border-green-500/30"
              },
              {
                title: "Extensible",
                description: "Add new models, vision backends, and policies with ease.",
                detail: "Plugin-friendly architecture for experimentation.",
                icon: "⚡",
                gradient: "from-orange-500/20 to-red-500/20",
                borderColor: "border-orange-500/30"
              }
            ].map((feature, index) => (
              <div
                key={index}
                role="listitem"
                className={`group relative p-6 rounded-2xl border ${feature.borderColor} bg-black/20 backdrop-blur-sm transform transition-all duration-500 hover:scale-105 hover:shadow-2xl hover:shadow-current/20`}
              >
                <div className={`absolute inset-0 bg-gradient-to-br ${feature.gradient} rounded-2xl opacity-0 group-hover:opacity-100 transition-opacity duration-500`} />
                <div className="relative">
                  <div className="text-3xl mb-4 transform group-hover:scale-110 transition-transform duration-300" aria-hidden>
                    {feature.icon}
                  </div>
                  <h3 className="text-xl font-bold text-white mb-1">{feature.title}</h3>
                  <p className="text-gray-300 leading-relaxed mb-2">{feature.description}</p>
                  <p className="text-sm text-gray-400">{feature.detail}</p>
                  <div className="mt-4">
                    <a href="#" className="text-sm text-council-blue hover:underline" onClick={(e) => e.preventDefault()} aria-label={`Learn more about ${feature.title}`}>
                      Learn more →
                    </a>
                  </div>
                </div>
              </div>
            ))}
          </div>

          {/* How it works & Stats */}
          <div className="mt-12 max-w-4xl mx-auto text-center text-gray-300">
            <h4 className="text-lg font-semibold mb-4">How it works</h4>
            <p className="text-sm leading-relaxed mb-6">Pakna runs local models and small, verifiable tools (SymPy for math) to provide transparent, reproducible answers — optionally using images you upload. You control your data and your models.</p>

            <div className="mt-8 text-center">
              <div className="inline-flex items-center gap-8 text-gray-400">
                <div className="text-center">
                  <div className="text-3xl font-bold text-white">Private</div>
                  <div className="text-sm">100% local</div>
                </div>
                <div className="h-8 w-px bg-gradient-to-b from-transparent via-gray-600 to-transparent" />
                <div className="text-center">
                  <div className="text-3xl font-bold text-white">Extensible</div>
                  <div className="text-sm">Add models</div>
                </div>
                <div className="h-8 w-px bg-gradient-to-b from-transparent via-gray-600 to-transparent" />
                <div className="text-center">
                  <div className="text-3xl font-bold text-white">Verifiable</div>
                  <div className="text-sm">SymPy checks</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Floating Particles */}
      <div className="absolute inset-0 pointer-events-none">
        {[...Array(20)].map((_, i) => (
          <div
            key={i}
            className="absolute w-1 h-1 bg-council-blue rounded-full animate-float"
            style={{
              left: `${Math.random() * 100}%`,
              top: `${Math.random() * 100}%`,
              animationDelay: `${i * 0.5}s`,
              opacity: 0.3 + Math.random() * 0.7,
            }}
          />
        ))}
      </div>
    </div>
  );
}