import { useCouncilStore } from "../store/councilStore";
import React, { Suspense, lazy, useEffect, useState, useCallback } from "react";

const LandingThreeScene = lazy(() => import("../components/LandingThreeScene"));

const features = [
  {
    title: "Multi-Model Council",
    description: "Combine several models and let them deliberate to produce more robust answers.",
    icon: "👥",
    gradient: "from-blue-500/20 to-purple-500/20"
  },
  {
    title: "Real-time streaming",
    description: "See model responses stream as they are generated for rapid feedback.",
    gradient: "from-yellow-500/20 to-orange-500/20"
  },
  {
    title: "Math Council",
    description: "Symbolic verification, SymPy-backed checks, and reproducible math reasoning.",
    icon: "🧮",
    gradient: "from-green-500/20 to-emerald-500/20"
  },
  {
    title: "Vision & image generation",
    description: "Upload images, ask questions, and generate illustrative visuals.",
    icon: "🖼️",
    gradient: "from-pink-500/20 to-rose-500/20"
  },
  {
    title: "Anonymous thinking & voting",
    description: "Models deliberate anonymously and vote on final answers to reduce bias.",
    gradient: "from-indigo-500/20 to-blue-500/20"
  },
  {
    title: "Custom configurations",
    description: "Tailor council members and parameters to your specific needs.",
    icon: "⚙️",
    gradient: "from-gray-500/20 to-slate-500/20"
  }
];

const councils = [
  {
    title: "General Council",
    description: "A general-purpose group of models excellent for conversational QA, reasoning, and creative tasks.",
    models: ["GPT-4", "Claude-3", "Llama-3", "Gemini"],
    icon: "💬",
    gradient: "from-blue-600 to-cyan-600"
  },
  {
    title: "Math Council",
    description: "Specialized models focused on symbolic math, verification, step-by-step solutions, and proofs.",
    models: ["Wolfram", "SymPy-integrated", "Proof-checking"],
    icon: "🔢",
    gradient: "from-purple-600 to-pink-600"
  }
];

const steps = [
  {
    number: "01",
    title: "Choose council",
    description: "Select between General or Math council based on your task requirements."
  },
  {
    number: "02",
    title: "Ask a question",
    description: "Type your question, upload files, or provide context for the council to analyze."
  },
  {
    number: "03",
    title: "Council deliberation",
    description: "Models think, debate, and vote anonymously to arrive at the best consensus."
  },
  {
    number: "04",
    title: "Receive answer",
    description: "Get a streamed, verifiable answer with step-by-step reasoning and citations."
  }
];

export function LandingPage() {
  const { setView, user, logout } = useCouncilStore();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const [activeSection, setActiveSection] = useState<string>("hero");

  // Handle scroll for header effect
  useEffect(() => {
    const handleScroll = () => {
      setScrolled(window.scrollY > 20);
    };
    window.addEventListener("scroll", handleScroll);
    return () => window.removeEventListener("scroll", handleScroll);
  }, []);

  // Smooth scroll helper
  const scrollToId = useCallback((id: string) => {
    setMobileOpen(false);
    const el = document.getElementById(id);
    if (!el) return;

    el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    setActiveSection(id);
    
    const heading = el.querySelector('h2, h3, h1');
    if (heading && (heading as HTMLElement).focus) {
      window.setTimeout(() => {
        try { (heading as HTMLElement).focus(); } catch {}
      }, 450);
    }
  }, []);

  // Simplified scroll-spy
  useEffect(() => {
    const handleScroll = () => {
      const sections = ['hero', 'features', 'councils', 'how'];
      const current = sections.find(section => {
        const el = document.getElementById(section);
        if (!el) return false;
        const rect = el.getBoundingClientRect();
        return rect.top <= 100 && rect.bottom >= 100;
      });
      if (current) setActiveSection(current);
    };

    window.addEventListener('scroll', handleScroll);
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  const handleGetStarted = () => {
    setView(user ? "chat" : "register");
  };

  const handleViewDemo = () => {
    setView("chat");
  };

  return (
    <div className="relative min-h-screen bg-gradient-to-br from-gray-950 via-black to-gray-950 overflow-x-hidden">
      {/* Enhanced Sticky Header */}
      <header 
        className={`sticky top-0 z-50 transition-all duration-300 ${
          scrolled 
            ? "bg-gray-900/95 backdrop-blur-xl border-b border-gray-800 shadow-2xl" 
            : "bg-transparent"
        }`}
      >
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between h-16">
            {/* Logo and Desktop Navigation */}
              <div className="flex items-center">
              <button 
                aria-label="Go to home" 
                className="flex items-center gap-2 text-lg font-bold tracking-tight text-white hover:opacity-90 transition-all duration-300"
                onClick={() => {
                  window.scrollTo({ top: 0, behavior: 'smooth' });
                  setActiveSection('hero');
                }}
              >
                <div className="w-8 h-8 bg-gradient-to-r from-blue-500 to-purple-600 rounded-lg flex items-center justify-center shadow-lg">
                  <span className="text-sm font-bold">PC</span>
                </div>
                <span className="bg-gradient-to-r from-blue-400 to-purple-400 bg-clip-text text-transparent">
                  Pakna Council
                </span>
              </button>

              <nav className="hidden md:flex items-center gap-6 ml-10">
                                {['features', 'councils', 'how'].map((item) => {
                  const label = item.charAt(0).toUpperCase() + item.slice(1);
                  const isActive = activeSection === item;
                  return (
                    <button
                      key={item}
                      onClick={() => scrollToId(item)}
                      aria-current={isActive ? 'true' : undefined}
                      className={`relative text-sm font-medium transition-all duration-300 py-2 px-1 ${
                        isActive 
                          ? 'text-white font-semibold' 
                          : 'text-gray-300 hover:text-white'
                      }`}
                    >
                      {label}
                      {isActive && (
                        <span className="absolute bottom-0 left-0 w-full h-0.5 bg-gradient-to-r from-blue-500 to-purple-500 rounded-full" />
                      )}
                    </button>
                  );
                })}
                <a href="/docs" className="text-sm font-medium text-gray-300 hover:text-white transition-colors py-2 px-1">
                  Docs
                </a>
              </nav>
            </div>

            {/* Auth Buttons & Mobile Toggle */}
            <div className="flex items-center gap-4">
              <div className="hidden md:flex items-center gap-3">
                {user ? (
                  <>
                    <button 
                      onClick={() => setView("chat")}
                      className="px-5 py-2 bg-gradient-to-r from-blue-600 to-purple-600 text-white font-semibold rounded-lg hover:shadow-xl hover:scale-105 transition-all duration-300 shadow-lg"
                    >
                      Open App
                    </button>
                    <button 
                      onClick={logout}
                      className="px-4 py-2 text-sm text-gray-400 hover:text-white transition-colors"
                    >
                      Logout
                    </button>
                  </>
                ) : (
                  <>
                    <button 
                      onClick={() => setView("login")}
                      className="px-5 py-2 text-sm font-medium text-gray-300 hover:text-white transition-colors"
                    >
                      Login
                    </button>
                    <button 
                      onClick={handleGetStarted}
                      className="px-5 py-2 bg-gradient-to-r from-blue-600 to-purple-600 text-white font-semibold rounded-lg hover:shadow-xl hover:scale-105 transition-all duration-300 shadow-lg"
                    >
                      Get Started
                    </button>
                  </>
                )}
              </div>

              {/* Mobile Menu Button */}
              <button
                className="md:hidden p-2 rounded-lg text-gray-400 hover:text-white hover:bg-gray-800/50 transition-all duration-300"
                aria-label={mobileOpen ? "Close menu" : "Open menu"}
                onClick={() => setMobileOpen(!mobileOpen)}
              >
                <div className="w-6 h-6 relative">
                  <span className={`absolute h-0.5 w-6 bg-current transform transition-all duration-300 ${mobileOpen ? 'rotate-45 top-3' : 'top-1'}`} />
                  <span className={`absolute h-0.5 w-6 bg-current top-3 transition-all duration-300 ${mobileOpen ? 'opacity-0' : 'opacity-100'}`} />
                  <span className={`absolute h-0.5 w-6 bg-current transform transition-all duration-300 ${mobileOpen ? '-rotate-45 top-3' : 'top-5'}`} />
                </div>
              </button>
            </div>
          </div>

          {/* Mobile Menu */}
          {mobileOpen && (
            <div className="md:hidden bg-gray-900/95 backdrop-blur-lg border-t border-gray-800 animate-slideDown">
              <div className="px-2 pt-2 pb-3 space-y-1">
                {['features', 'councils', 'how'].map((item) => {
                  const label = item.charAt(0).toUpperCase() + item.slice(1);
                  const isActive = activeSection === item;
                  return (
                    <button
                      key={item}
                      onClick={() => scrollToId(item)}
                      aria-current={isActive ? 'true' : undefined}
                      className={`block w-full text-left px-4 py-3 text-base font-medium transition-all duration-300 rounded-lg ${
                        isActive 
                          ? 'text-white bg-gradient-to-r from-blue-500/20 to-purple-500/20' 
                          : 'text-gray-300 hover:text-white hover:bg-gray-800/50'
                      }`}
                    >
                      {label}
                    </button>
                  );
                })}
                <a href="/docs" className="block px-4 py-3 text-base font-medium text-gray-300 hover:text-white hover:bg-gray-800/50 rounded-lg transition-all duration-300">
                  Documentation
                </a>
                
                <div className="pt-4 border-t border-gray-800 mt-2">
                  {user ? (
                    <div className="space-y-2">
                      <button 
                        onClick={() => { setMobileOpen(false); setView("chat"); }}
                        className="w-full px-4 py-3 bg-gradient-to-r from-blue-600 to-purple-600 text-white font-semibold rounded-lg hover:shadow-lg transition-all duration-300"
                      >
                        Open App
                      </button>
                      <button 
                        onClick={() => { setMobileOpen(false); logout(); }}
                        className="w-full px-4 py-3 text-center text-gray-400 hover:text-white transition-colors"
                      >
                        Logout
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-2">
                      <button 
                        onClick={() => { setMobileOpen(false); setView("login"); }}
                        className="w-full px-4 py-3 text-center text-gray-300 hover:text-white hover:bg-gray-800/50 rounded-lg transition-all duration-300"
                      >
                        Login
                      </button>
                      <button 
                        onClick={handleGetStarted}
                        className="w-full px-4 py-3 bg-gradient-to-r from-blue-600 to-purple-600 text-white font-semibold rounded-lg hover:shadow-lg transition-all duration-300"
                      >
                        Get Started
                      </button>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      </header>

      {/* 3D Canvas Background */}
      <Suspense 
        fallback={
          <div className="fixed inset-0 z-0 bg-gradient-to-br from-gray-950 via-black to-gray-950">
            <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,_var(--tw-gradient-stops))] from-blue-500/5 via-transparent to-transparent" />
          </div>
        }
      >
        <LandingThreeScene />
      </Suspense>

      {/* Animated Background Effects */}
      <div className="fixed inset-0 overflow-hidden pointer-events-none z-0">
        <div className="absolute top-1/4 left-1/4 w-[500px] h-[500px] bg-blue-500/5 rounded-full blur-3xl animate-pulse-slow" />
        <div className="absolute bottom-1/4 right-1/4 w-[400px] h-[400px] bg-purple-500/5 rounded-full blur-3xl animate-pulse-slow delay-1000" />
        <div className="absolute top-1/2 left-1/2 w-[300px] h-[300px] bg-cyan-500/5 rounded-full blur-2xl animate-pulse-slow delay-500" />
      </div>

      {/* Floating Particles */}
      <div className="fixed inset-0 pointer-events-none z-0">
        {[...Array(30)].map((_, i) => (
          <div 
            key={i}
            className="absolute w-[2px] h-[2px] bg-gradient-to-r from-blue-400/40 to-purple-400/40 rounded-full animate-float"
            style={{
              left: `${(i * 5) % 100}%`,
              top: `${(i * 7) % 100}%`,
              animationDelay: `${i * 0.15}s`,
              animationDuration: `${4 + (i % 4)}s`,
              opacity: 0.3 + (i % 3) * 0.2
            }}
          />
        ))}
      </div>

      {/* Main Content */}
      <main className="relative z-10">
        {/* Hero Section */}
        <section id="hero" className="relative px-4 sm:px-6 lg:px-8 max-w-7xl mx-auto pt-28 pb-36">
          <div className="text-center relative z-10">
            <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-gray-900/50 backdrop-blur-sm border border-gray-800 mb-8 animate-fadeIn">
              <span className="w-2 h-2 bg-green-400 rounded-full animate-pulse" />
              <span className="text-sm font-medium text-gray-300">Live AI Council Platform</span>
              <span className="text-xs text-gray-500">• Beta</span>
            </div>
            
            <h1 className="text-5xl md:text-7xl lg:text-8xl font-bold tracking-tight mb-6 animate-fadeInUp">
              <span className="bg-gradient-to-r from-blue-400 via-purple-400 to-cyan-400 bg-clip-text text-transparent animate-gradient">
                Collective
              </span>
              <br />
              <span className="text-white">AI Intelligence</span>
            </h1>
            
            <p className="text-xl md:text-2xl text-gray-300 max-w-3xl mx-auto mb-10 animate-fadeInUp delay-100">
              Harness the power of multiple AI models working together. Get more accurate, 
              verified answers through collaborative deliberation and voting.
            </p>
            
            <div className="flex flex-col sm:flex-row items-center justify-center gap-4 mb-8 animate-fadeInUp delay-200">
              <button 
                onClick={handleGetStarted}
                className="group relative px-8 py-4 bg-gradient-to-r from-blue-600 via-purple-600 to-cyan-600 text-white font-bold rounded-xl hover:shadow-2xl hover:scale-105 transition-all duration-300 shadow-lg animate-pulse-slow"
              >
                <span className="relative z-10 flex items-center gap-2">
                  {user ? 'Launch Council' : 'Start Free Trial'}
                  <svg className="w-5 h-5 group-hover:translate-x-1 transition-transform" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
                  </svg>
                </span>
                <div className="absolute inset-0 rounded-xl bg-gradient-to-r from-blue-700 via-purple-700 to-cyan-700 opacity-0 group-hover:opacity-100 transition-opacity duration-300 blur-xl" />
              </button>
              
              <button 
                onClick={handleViewDemo}
                className="group px-8 py-4 border-2 border-gray-700 text-gray-300 font-semibold rounded-xl hover:border-white hover:text-white hover:bg-white/5 transition-all duration-300 flex items-center gap-2"
              >
                View Live Demo
                <svg className="w-5 h-5 group-hover:rotate-90 transition-transform" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z" />
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
              </button>
            </div>
            
            <div className="flex items-center justify-center gap-6 text-sm text-gray-400 animate-fadeInUp delay-300">
              <span className="flex items-center gap-2">
                <svg className="w-4 h-4 text-green-400" fill="currentColor" viewBox="0 0 20 20">
                  <path fillRule="evenodd" d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z" clipRule="evenodd" />
                </svg>
                No credit card required
              </span>
              <span className="flex items-center gap-2">
                <svg className="w-4 h-4 text-blue-400" fill="currentColor" viewBox="0 0 20 20">
                  <path fillRule="evenodd" d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z" clipRule="evenodd" />
                </svg>
                100 free council sessions
              </span>
            </div>
          </div>
        </section>

        {/* Video section removed: VideoGenerator is available in the chat page instead */}

        {/* Features Section */}
        <section id="features" className="px-4 sm:px-6 lg:px-8 max-w-7xl mx-auto py-24 scroll-mt-20"> 
          <div className="text-center mb-16">
            <h2 tabIndex={-1} className="text-4xl md:text-5xl font-bold text-white mb-4 animate-fadeInUp">
              Powerful Features
            </h2>
            <p className="text-xl text-gray-400 max-w-3xl mx-auto animate-fadeInUp delay-100">
              Everything you need to leverage collective AI intelligence
            </p>
          </div>
          
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {features.map((feature, index) => (
              <div 
                key={index}
                className="group relative p-6 rounded-2xl bg-gray-900/30 backdrop-blur-sm border border-gray-800 hover:border-blue-500/50 transition-all duration-500 hover:scale-[1.02] hover:shadow-2xl animate-fadeInUp"
                style={{ animationDelay: `${index * 100}ms` }}
              >
                <div className={`absolute inset-0 bg-gradient-to-br ${feature.gradient} opacity-0 group-hover:opacity-100 transition-opacity duration-500 rounded-2xl`} />
                <div className="relative z-10">
                  <div className="w-14 h-14 flex items-center justify-center text-2xl bg-gray-900/50 rounded-xl mb-4 group-hover:scale-110 transition-transform duration-300">
                    {feature.icon}
                  </div>
                  <h3 className="text-xl font-semibold text-white mb-3">
                    {feature.title}
                  </h3>
                  <p className="text-gray-400">
                    {feature.description}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Councils Section */}
        <section id="councils" className="px-4 sm:px-6 lg:px-8 max-w-7xl mx-auto py-24 scroll-mt-20"> 
          <div className="text-center mb-16">
            <h2 tabIndex={-1} className="text-4xl md:text-5xl font-bold text-white mb-4 animate-fadeInUp">
              Specialized Councils
            </h2>
            <p className="text-xl text-gray-400 max-w-3xl mx-auto animate-fadeInUp delay-100">
              Choose the right council for your specific needs
            </p>
          </div>
          
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
            {councils.map((council, index) => (
              <div 
                key={index}
                className="group relative p-8 rounded-2xl bg-gray-900/30 backdrop-blur-sm border border-gray-800 hover:shadow-2xl transition-all duration-500 animate-fadeInUp"
                style={{ animationDelay: `${index * 150}ms` }}
              >
                <div className={`absolute inset-0 bg-gradient-to-br ${council.gradient} opacity-0 group-hover:opacity-10 transition-opacity duration-500 rounded-2xl`} />
                
                <div className="relative z-10">
                  <div className="flex items-start gap-4 mb-6">
                    <div className="text-4xl group-hover:scale-110 transition-transform duration-300">{council.icon}</div>
                    <div>
                      <h3 className="text-2xl font-bold text-white mb-2">{council.title}</h3>
                      <p className="text-gray-400">{council.description}</p>
                    </div>
                  </div>
                  
                  <div className="mt-8">
                    <div className="text-sm font-medium text-gray-300 mb-3">Featured Models:</div>
                    <div className="flex flex-wrap gap-2">
                      {council.models.map((model, i) => (
                        <span 
                          key={i}
                          className="px-3 py-1.5 bg-gray-800/50 text-gray-300 rounded-full text-sm border border-gray-700 group-hover:border-blue-500/50 transition-colors"
                        >
                          {model}
                        </span>
                      ))}
                    </div>
                  </div>
                  
                  <button 
                    onClick={handleViewDemo}
                    className="mt-8 w-full py-3.5 bg-gray-800/30 hover:bg-gray-700/50 text-white font-medium rounded-lg transition-all duration-300 border border-gray-700 hover:border-blue-500/50 group-hover:scale-[1.02]"
                  >
                    Try {council.title}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* How It Works Section */}
        <section id="how" className="px-4 sm:px-6 lg:px-8 max-w-7xl mx-auto py-24 scroll-mt-20"> 
          <div className="text-center mb-16">
            <h2 tabIndex={-1} className="text-4xl md:text-5xl font-bold text-white mb-4 animate-fadeInUp">
              How It Works
            </h2>
            <p className="text-xl text-gray-400 max-w-3xl mx-auto animate-fadeInUp delay-100">
              Simple four-step process to get better answers
            </p>
          </div>
          
          <div className="relative">
            {/* Timeline line */}
            <div className="hidden lg:block absolute left-1/2 top-0 bottom-0 w-1 bg-gradient-to-b from-blue-500 via-purple-500 to-cyan-500 transform -translate-x-1/2" />
            
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 lg:gap-12">
              {steps.map((step, index) => (
                <div 
                  key={index}
                  className={`relative animate-fadeInUp`}
                  style={{ animationDelay: `${index * 150}ms` }}
                >
                  {/* Timeline dot */}
                  <div className="hidden lg:block absolute top-6 w-4 h-4 bg-gradient-to-r from-blue-500 to-purple-500 rounded-full transform -translate-x-1/2 left-1/2 z-10" />
                  
                  <div className={`group p-6 rounded-2xl bg-gray-900/30 backdrop-blur-sm border border-gray-800 hover:border-blue-500/50 transition-all duration-500 ${
                    index % 2 === 0 ? 'lg:mr-8' : 'lg:ml-8'
                  }`}>
                    <div className="flex items-start gap-4">
                      <div className="text-5xl font-bold bg-gradient-to-r from-blue-500 to-purple-500 bg-clip-text text-transparent">
                        {step.number}
                      </div>
                      <div>
                        <h3 className="text-2xl font-bold text-white mb-2 group-hover:text-blue-400 transition-colors">
                          {step.title}
                        </h3>
                        <p className="text-gray-400">
                          {step.description}
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* CTA Section */}
        <section className="px-4 sm:px-6 lg:px-8 max-w-7xl mx-auto py-24">
          <div className="relative rounded-3xl overflow-hidden animate-fadeInUp">
            <div className="absolute inset-0 bg-gradient-to-r from-blue-600/20 via-purple-600/20 to-cyan-600/20" />
            <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,_var(--tw-gradient-stops))] from-blue-500/10 via-transparent to-transparent" />
            <div className="absolute inset-0 bg-gradient-to-t from-gray-950/50 to-transparent" />
            
            <div className="relative z-10 text-center px-8 py-16">
              <h2 className="text-4xl md:text-5xl font-bold text-white mb-6">
                Ready to experience collective AI intelligence?
              </h2>
              <p className="text-xl text-gray-300 max-w-2xl mx-auto mb-10">
                Join thousands of users who get better answers through AI collaboration.
              </p>
              
              <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
                <button 
                  onClick={handleGetStarted}
                  className="group px-10 py-4 bg-white text-gray-900 font-bold rounded-xl hover:scale-105 transition-all duration-300 text-lg shadow-2xl flex items-center gap-2"
                >
                  {user ? 'Launch Council' : 'Start Free Trial'}
                  <svg className="w-5 h-5 group-hover:translate-x-1 transition-transform" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
                  </svg>
                </button>
                <button 
                  onClick={() => scrollToId('features')}
                  className="px-10 py-4 border-2 border-white/20 text-white font-semibold rounded-xl hover:border-white hover:bg-white/5 transition-all duration-300"
                >
                  Learn More
                </button>
              </div>
              
              <p className="text-sm text-gray-400 mt-8">
                Free forever plan available • No credit card required • 24/7 Support
              </p>
            </div>
          </div>
        </section>

        {/* Footer */}
        <footer className="border-t border-gray-800 mt-20">
          <div className="px-4 sm:px-6 lg:px-8 max-w-7xl mx-auto py-12">
            <div className="flex flex-col md:flex-row justify-between items-center gap-8">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 bg-gradient-to-r from-blue-500 to-purple-600 rounded-lg flex items-center justify-center shadow-lg">
                  <span className="text-lg font-bold">PC</span>
                </div>
                <div>
                  <div className="text-lg font-bold text-white">Pakna Council</div>
                  <div className="text-sm text-gray-400">Collective AI Intelligence Platform</div>
                </div>
              </div>
              
              <div className="text-center md:text-right">
                <div className="text-sm text-gray-400 mb-2">
                  Built with React, Django, and cutting-edge AI models
                </div>
                <div className="flex items-center justify-center md:justify-end gap-6">
                  {['GitHub', 'Documentation', 'Terms', 'Privacy'].map((item) => (
                    <a 
                      key={item}
                      href="#" 
                      onClick={(e) => e.preventDefault()}
                      className="text-gray-400 hover:text-white transition-colors hover:scale-105 inline-block"
                    >
                      {item}
                    </a>
                  ))}
                </div>
              </div>
            </div>
            
            <div className="mt-8 pt-8 border-t border-gray-800 text-center text-sm text-gray-500">
              © {new Date().getFullYear()} Pakna Council. All rights reserved.
            </div>
          </div>
        </footer>
      </main>
    </div>
  );
}

// Add these styles to your global CSS
const styles = `
@keyframes fadeInUp {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes float {
  0%, 100% {
    transform: translateY(0) translateX(0);
  }
  50% {
    transform: translateY(-20px) translateX(10px);
  }
}

@keyframes gradient {
  0%, 100% {
    background-position: 0% 50%;
  }
  50% {
    background-position: 100% 50%;
  }
}

@keyframes pulse-slow {
  0%, 100% {
    opacity: 0.05;
  }
  50% {
    opacity: 0.1;
  }
}

@keyframes slideDown {
  from {
    opacity: 0;
    transform: translateY(-10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.animate-fadeInUp {
  animation: fadeInUp 0.6s ease-out forwards;
}

.animate-float {
  animation: float 3s ease-in-out infinite;
}

.animate-gradient {
  background-size: 200% auto;
  animation: gradient 3s ease infinite;
}

.animate-pulse-slow {
  animation: pulse-slow 4s ease-in-out infinite;
}

.animate-slideDown {
  animation: slideDown 0.3s ease-out;
}
`;

// Add this to your global stylesheet