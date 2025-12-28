import { FormEvent, useState, useEffect } from "react";
import { useCouncilStore } from "../store/councilStore";
import { motion, AnimatePresence } from "framer-motion";

export function LoginPage() {
  const { login, setView, addToast } = useCouncilStore();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [activeField, setActiveField] = useState<"username" | "password" | null>(null);
  
  // Particles effect
  const [particles, setParticles] = useState<Array<{x: number, y: number, size: number, speed: number}>>([]);

  useEffect(() => {
    // Generate floating particles
    const newParticles = Array.from({ length: 20 }).map(() => ({
      x: Math.random() * 100,
      y: Math.random() * 100,
      size: Math.random() * 2 + 1,
      speed: Math.random() * 0.5 + 0.2,
    }));
    setParticles(newParticles);
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError("Please fill in all fields");
      return;
    }

    setIsLoading(true);
    setError(null);
    
    const res = await login(username.trim(), password);
    
    if (!res.ok) {
      setError(res.error || "Login failed. Please check your credentials.");
      // Shake animation on error
      const form = e.target as HTMLFormElement;
      form.style.animation = 'shake 0.5s ease-in-out';
      setTimeout(() => {
        form.style.animation = '';
      }, 500);
    }
    
    setIsLoading(false);
  };

  return (
    <div className="relative min-h-screen flex items-center justify-center p-6 overflow-hidden">
      {/* Animated background */}
      <div className="absolute inset-0 bg-gradient-to-br from-black via-gray-900 to-black">
        {/* Grid pattern */}
        <div className="absolute inset-0 bg-[linear-gradient(rgba(59,130,246,0.1)_1px,transparent_1px),linear-gradient(90deg,rgba(59,130,246,0.1)_1px,transparent_1px)] bg-[size:50px_50px]" />
        
        {/* Floating particles */}
        {particles.map((particle, i) => (
          <motion.div
            key={i}
            className="absolute rounded-full bg-council-blue/30"
            style={{
              left: `${particle.x}%`,
              top: `${particle.y}%`,
              width: particle.size,
              height: particle.size,
            }}
            animate={{
              y: [0, -20, 0],
              x: [0, Math.sin(i) * 10, 0],
            }}
            transition={{
              duration: 2 + particle.speed,
              repeat: Infinity,
              ease: "easeInOut",
            }}
          />
        ))}
        
        {/* Gradient orbs */}
        <div className="absolute top-1/4 -left-32 w-96 h-96 bg-council-blue/10 rounded-full blur-3xl" />
        <div className="absolute bottom-1/4 -right-32 w-96 h-96 bg-purple-500/10 rounded-full blur-3xl" />
      </div>

      {/* Back button */}
      <button
        onClick={() => setView("landing")}
        className="absolute top-6 left-6 group z-50"
      >
        <motion.div
          className="flex items-center gap-2 text-gray-400 hover:text-white transition-colors"
          whileHover={{ x: -5 }}
        >
          <svg className="w-5 h-5 transform group-hover:-translate-x-1 transition-transform" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 19l-7-7m0 0l7-7m-7 7h18" />
          </svg>
          <span className="text-sm font-medium">Back to Home</span>
        </motion.div>
      </button>

      {/* Main card */}
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
        className="relative w-full max-w-md z-10"
      >
        {/* Glassmorphism card */}
        <div className="relative rounded-3xl border border-white/10 bg-white/5 backdrop-blur-xl p-8 shadow-2xl">
          {/* Card glow effect */}
          <div className="absolute inset-0 rounded-3xl bg-gradient-to-r from-council-blue/20 via-purple-500/20 to-cyan-500/20 blur-xl opacity-50" />
          
          <div className="relative">
            {/* Header */}
            <div className="mb-8 text-center">
              <motion.div
                initial={{ scale: 0.9 }}
                animate={{ scale: 1 }}
                transition={{ type: "spring", stiffness: 200 }}
                className="inline-block"
              >
                <div className="mb-4 relative">
                  <div className="absolute inset-0 bg-gradient-to-r from-council-blue to-purple-500 blur-lg opacity-50 rounded-full" />
                  <div className="relative w-20 h-20 mx-auto rounded-full border-2 border-white/10 bg-black/30 flex items-center justify-center">
                    <svg className="w-10 h-10 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
                    </svg>
                  </div>
                </div>
                <h1 className="text-3xl font-bold bg-gradient-to-r from-white via-blue-100 to-white bg-clip-text text-transparent">
                  Welcome Back
                </h1>
                <p className="mt-2 text-gray-400">Enter your credentials to access the council</p>
              </motion.div>
            </div>

            <form onSubmit={submit} className="space-y-6">
              {/* Username field */}
              <div className="relative">
                <motion.div
                  animate={{
                    scale: activeField === "username" ? 1.02 : 1,
                  }}
                  className="relative"
                >
                  <label htmlFor="login-username" className="sr-only">Username</label>
                  <input
                    id="login-username"
                    aria-describedby="username-help"
                    placeholder="Username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    onFocus={() => setActiveField("username")}
                    onBlur={() => setActiveField(null)}
                    className="peer w-full rounded-xl border-2 border-white/10 bg-black/30 px-4 py-3.5 text-white placeholder-gray-400 focus:border-council-blue focus:outline-none focus:ring-2 focus:ring-council-blue/30 transition-all duration-300"
                  />
                  <div id="username-help" className="mt-1 text-xs text-gray-500">Choose a display name (kept locally).</div>
                </motion.div>
              </div>

              {/* Password field */}
              <div className="relative">
                <motion.div
                  animate={{
                    scale: activeField === "password" ? 1.02 : 1,
                  }}
                  className="relative"
                >
                  <label htmlFor="login-password" className="sr-only">Password</label>
                  <input
                    id="login-password"
                    aria-describedby="password-help"
                    type={showPassword ? "text" : "password"}
                    placeholder="Password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onFocus={() => setActiveField("password")}
                    onBlur={() => setActiveField(null)}
                    className="peer w-full rounded-xl border-2 border-white/10 bg-black/30 px-4 py-3.5 text-white placeholder-gray-400 focus:border-council-blue focus:outline-none focus:ring-2 focus:ring-council-blue/30 transition-all duration-300"
                  />
                  <div id="password-help" className="absolute right-3 top-3.5 flex items-center gap-2">
                    <button
                      type="button"
                      aria-pressed={showPassword}
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      onClick={() => setShowPassword((s) => !s)}
                      className="text-gray-400 hover:text-white focus:outline-none focus:ring-1 focus:ring-council-blue/40 rounded"
                    >
                      {showPassword ? (
                        <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242" />
                        </svg>
                      ) : (
                        <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                        </svg>
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => addToast("Password recovery is not configured yet.", "info")}
                      className="text-xs text-gray-400 hover:text-white focus:outline-none"
                      aria-label="Forgot password"
                    >
                      Forgot?
                    </button>
                  </div>
                </motion.div>
              </div>

              {/* Error message */}
              <AnimatePresence>
                {error && (
                  <motion.div
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    exit={{ opacity: 0, height: 0 }}
                    className="rounded-lg bg-red-500/10 border border-red-500/20 p-3"
                  >
                    <div className="flex items-center gap-2 text-red-400 text-sm">
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                      </svg>
                      <span>{error}</span>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>

              {/* Submit button */}
              <motion.button
                type="submit"
                disabled={isLoading}
                whileHover={{ scale: 1.02 }}
                whileTap={{ scale: 0.98 }}
                className="relative w-full overflow-hidden rounded-xl bg-gradient-to-r from-council-blue to-purple-600 py-4 text-white font-semibold shadow-lg shadow-council-blue/30 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <div className="relative flex items-center justify-center gap-2">
                  {isLoading ? (
                    <>
                      <motion.div
                        animate={{ rotate: 360 }}
                        transition={{ duration: 1, repeat: Infinity, ease: "linear" }}
                        className="w-5 h-5 border-2 border-white/30 border-t-white rounded-full"
                      />
                      Signing in...
                    </>
                  ) : (
                    <>
                      Sign in
                      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 16l-4-4m0 0l4-4m-4 4h14m-5 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h7a3 3 0 013 3v1" />
                      </svg>
                    </>
                  )}
                </div>
                {!isLoading && (
                  <motion.div
                    initial={{ x: "-100%" }}
                    whileHover={{ x: "100%" }}
                    transition={{ duration: 0.6 }}
                    className="absolute inset-0 bg-gradient-to-r from-transparent via-white/20 to-transparent"
                  />
                )}
              </motion.button>

              {/* Divider */}
              <div className="relative">
                <div className="absolute inset-0 flex items-center">
                  <div className="w-full border-t border-white/10" />
                </div>
                <div className="relative flex justify-center text-sm">
                  <span className="px-2 bg-black/30 text-gray-500">New to council?</span>
                </div>
              </div>

              {/* Register link */}
              <motion.button
                type="button"
                onClick={() => setView("register")}
                whileHover={{ scale: 1.02 }}
                className="w-full rounded-xl border-2 border-white/10 bg-transparent py-3.5 text-white font-medium hover:border-council-blue/50 hover:bg-council-blue/5 transition-all duration-300"
              >
                <div className="flex items-center justify-center gap-2">
                  Create New Council
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M18 9v3m0 0v3m0-3h3m-3 0h-3m-2-5a4 4 0 11-8 0 4 4 0 018 0zM3 20a6 6 0 0112 0v1H3v-1z" />
                  </svg>
                </div>
              </motion.button>
            </form>

            {/* Footer note */}
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.5 }}
              className="mt-8 text-center text-xs text-gray-500"
            >
              <p>Your data remains on your machine • Secured with local encryption</p>
            </motion.div>
          </div>
        </div>
      </motion.div>

      {/* CSS for shake animation */}
      <style>{`
        @keyframes shake {
          0%, 100% { transform: translateX(0); }
          10%, 30%, 50%, 70%, 90% { transform: translateX(-5px); }
          20%, 40%, 60%, 80% { transform: translateX(5px); }
        }
      `}</style>
    </div>
  );
}