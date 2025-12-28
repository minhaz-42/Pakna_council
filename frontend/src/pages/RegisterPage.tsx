import { FormEvent, useState, useEffect, useRef } from "react";
import { useCouncilStore } from "../store/councilStore";
import { motion, AnimatePresence } from "framer-motion";

export function RegisterPage() {
  const { register, setView, addToast } = useCouncilStore();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [activeField, setActiveField] = useState<"username" | "password" | "confirm" | null>(null);
  const [passwordStrength, setPasswordStrength] = useState(0);
  const [passwordSuggestions, setPasswordSuggestions] = useState<string[]>([]);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  
  const particlesRef = useRef<HTMLDivElement>(null);

  // Calculate password strength (simple, helpful guidance)
  useEffect(() => {
    let strength = 0;
    const suggestions: string[] = [];

    if (password.length >= 8) strength += 25; else suggestions.push("At least 8 characters");
    if (/[A-Z]/.test(password)) strength += 25; else suggestions.push("Add an uppercase letter");
    if (/[a-z]/.test(password)) strength += 25; else suggestions.push("Add a lowercase letter");
    if (/[0-9]/.test(password)) strength += 15; else suggestions.push("Include a number");
    if (/[^A-Za-z0-9]/.test(password)) strength += 10; else suggestions.push("Add a special character")

    setPasswordStrength(Math.min(strength, 100));
    setPasswordSuggestions(suggestions);
  }, [password]);

  // Create subtle particle effect (purely decorative)
  useEffect(() => {
    if (!particlesRef.current) return;

    const container = particlesRef.current;
    const particles: HTMLDivElement[] = [];

    for (let i = 0; i < 12; i++) {
      const particle = document.createElement("div");
      particle.className = "absolute rounded-full bg-gradient-to-br from-council-blue to-purple-500";
      const size = Math.random() * 4 + 2;
      particle.style.width = `${size}px`;
      particle.style.height = `${size}px`;
      particle.style.left = `${Math.random() * 100}%`;
      particle.style.top = `${Math.random() * 100}%`;
      particle.style.opacity = `${Math.random() * 0.25 + 0.05}`;

      container.appendChild(particle);
      particles.push(particle);
    }

    let cancelled = false;
    const animate = () => {
      if (cancelled) return;
      particles.forEach((particle) => {
        const currentTop = parseFloat(particle.style.top) || 0;
        let newTop = currentTop - 0.08;
        if (newTop < -10) newTop = 110;
        particle.style.top = `${newTop}%`;
        const drift = Math.sin(Date.now() / 1500 + parseFloat(particle.style.left || '0')) * 0.3;
        particle.style.left = `${parseFloat(particle.style.left || '0') + drift}%`;
      });
      requestAnimationFrame(animate);
    };

    const animationId = requestAnimationFrame(animate);

    return () => {
      cancelled = true;
      cancelAnimationFrame(animationId);
      particles.forEach(particle => particle.remove());
    };
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    // Validation
    if (!username.trim() || !password || !confirm) {
      setError("Please fill in all fields");
      return;
    }

    if (username.length < 3) {
      setError("Username must be at least 3 characters");
      return;
    }

    if (password !== confirm) {
      setError("Passwords do not match");
      return;
    }

    if (passwordStrength < 60) {
      setError("Password is too weak. Please strengthen it.");
      return;
    }

    setIsLoading(true);
    const res = await register(username.trim(), password);
    
    if (!res.ok) {
      setError(res.error || "Registration failed. Username may already exist.");
    }
    
    setIsLoading(false);
  };

  const getStrengthColor = (strength: number) => {
    if (strength < 30) return "bg-red-500";
    if (strength < 60) return "bg-yellow-500";
    if (strength < 80) return "bg-blue-500";
    return "bg-green-500";
  };

  const getStrengthText = (strength: number) => {
    if (strength < 30) return "Very Weak";
    if (strength < 60) return "Weak";
    if (strength < 80) return "Good";
    if (strength < 95) return "Strong";
    return "Very Strong";
  };

  return (
    <div className="relative min-h-screen flex items-center justify-center p-6 overflow-hidden bg-gradient-to-br from-black via-gray-900 to-black">
      {/* Animated particles */}
      <div ref={particlesRef} className="absolute inset-0 overflow-hidden" />
      
      {/* Background gradients */}
      <div className="absolute inset-0">
        <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-council-blue/10 rounded-full blur-3xl animate-pulse" />
        <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-purple-500/10 rounded-full blur-3xl animate-pulse delay-1000" />
        <div className="absolute top-3/4 left-1/2 w-64 h-64 bg-cyan-500/10 rounded-full blur-3xl animate-pulse delay-500" />
      </div>

      {/* Back button */}
      <motion.button
        onClick={() => setView("landing")}
        className="absolute top-6 left-6 group z-50"
        whileHover={{ x: -5 }}
      >
        <div className="flex items-center gap-2 text-gray-400 hover:text-white transition-colors">
          <svg className="w-5 h-5 transform group-hover:-translate-x-1 transition-transform" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 19l-7-7m0 0l7-7m-7 7h18" />
          </svg>
          <span className="text-sm font-medium">Back to Home</span>
        </div>
      </motion.button>

      {/* Main content */}
      <motion.div
        initial={{ opacity: 0, scale: 0.95 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 0.4 }}
        className="relative w-full max-w-lg z-10"
      >
        {/* Glassmorphism container */}
        <div className="relative rounded-3xl border border-white/10 bg-white/5 backdrop-blur-xl p-8 shadow-2xl">
          {/* Glow effect */}
          <div className="absolute inset-0 rounded-3xl bg-gradient-to-r from-council-blue/20 via-purple-500/20 to-cyan-500/20 blur-xl opacity-50" />
          
          <div className="relative">
            {/* Header */}
            <div className="mb-8 text-center">
              <motion.div
                initial={{ y: -20 }}
                animate={{ y: 0 }}
                className="mb-4 relative"
              >
                <div className="absolute inset-0 bg-gradient-to-r from-council-blue to-purple-500 blur-lg opacity-50 rounded-full" />
                <div className="relative w-20 h-20 mx-auto rounded-full border-2 border-white/10 bg-black/30 flex items-center justify-center">
                  <svg className="w-10 h-10 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" />
                  </svg>
                </div>
              </motion.div>
              
              <h1 className="text-3xl font-bold bg-gradient-to-r from-white via-blue-100 to-white bg-clip-text text-transparent">
                Create Council
              </h1>
              <p className="mt-2 text-gray-400">Join your private AI deliberation space</p>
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
                  <label htmlFor="register-username" className="sr-only">Username</label>
                  <input
                    id="register-username"
                    aria-describedby="register-username-help"
                    placeholder="Username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    onFocus={() => setActiveField("username")}
                    onBlur={() => setActiveField(null)}
                    className="peer w-full rounded-xl border-2 border-white/10 bg-black/30 px-4 py-3.5 text-white placeholder-gray-400 focus:border-council-blue focus:outline-none focus:ring-2 focus:ring-council-blue/30 transition-all duration-300"
                  />
                  <div id="register-username-help" className="mt-1 text-xs text-gray-500">Choose a name for your council profile (local only).</div>
                </motion.div>
                {username && username.length < 3 && (
                  <motion.p 
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    className="mt-1 text-xs text-red-400"
                    role="alert"
                  >
                    Username must be at least 3 characters
                  </motion.p>
                )}
              </div>

              {/* Password field */}
              <div className="relative">
                <motion.div
                  animate={{
                    scale: activeField === "password" ? 1.02 : 1,
                  }}
                  className="relative"
                >
                  <input
                    id="register-password"
                    aria-describedby="password-strength"
                    type={showPassword ? "text" : "password"}
                    placeholder="Password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onFocus={() => setActiveField("password")}
                    onBlur={() => setActiveField(null)}
                    className="peer w-full rounded-xl border-2 border-white/10 bg-black/30 px-4 py-3.5 text-white placeholder-gray-400 focus:border-council-blue focus:outline-none focus:ring-2 focus:ring-council-blue/30 transition-all duration-300 pr-12"
                  />
                  <label htmlFor="register-password" className="absolute left-4 -top-2.5 px-1 text-xs font-medium text-gray-400 bg-black/30 transition-all duration-300 peer-placeholder-shown:top-3.5 peer-placeholder-shown:text-sm peer-placeholder-shown:text-gray-500 peer-focus:-top-2.5 peer-focus:text-xs peer-focus:text-council-blue">
                    Password
                  </label>
                  <div className="absolute right-3 top-3.5 flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-pressed={showPassword}
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      className="text-gray-500 hover:text-white transition-colors focus:outline-none focus:ring-1 focus:ring-council-blue/40 rounded"
                    >
                      {showPassword ? (
                        <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.878 9.878L6.59 6.59m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
                        </svg>
                      ) : (
                        <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                        </svg>
                      )}
                    </button>
                  </div>
                </motion.div>

                {/* Password strength meter */}
                {password && (
                  <motion.div
                    id="password-strength"
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    className="mt-3 space-y-2"
                    aria-live="polite"
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-gray-400">Password strength</span>
                      <span className={`font-medium ${passwordStrength < 30 ? "text-red-400" : passwordStrength < 60 ? "text-yellow-400" : passwordStrength < 80 ? "text-blue-400" : "text-green-400"}`}>
                        {getStrengthText(passwordStrength)}
                      </span>
                    </div>
                    <div className="h-1.5 w-full bg-white/10 rounded-full overflow-hidden">
                      <motion.div
                        initial={{ width: 0 }}
                        animate={{ width: `${passwordStrength}%` }}
                        transition={{ type: "spring", stiffness: 200 }}
                        className={`h-full ${getStrengthColor(passwordStrength)}`}
                      />
                    </div>
                    
                    {/* Password suggestions */}
                    <AnimatePresence>
                      {passwordSuggestions.length > 0 && passwordStrength < 80 && (
                        <motion.ul
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: "auto" }}
                          exit={{ opacity: 0, height: 0 }}
                          className="space-y-1 text-xs text-gray-400 pl-4"
                        >
                          {passwordSuggestions.map((suggestion, index) => (
                            <motion.li
                              key={index}
                              initial={{ x: -10, opacity: 0 }}
                              animate={{ x: 0, opacity: 1 }}
                              transition={{ delay: index * 0.1 }}
                              className="flex items-center gap-2"
                            >
                              <div className="w-1 h-1 bg-gray-500 rounded-full" />
                              {suggestion}
                            </motion.li>
                          ))}
                        </motion.ul>
                      )}
                    </AnimatePresence>
                  </motion.div>
                )}
              </div>

              {/* Confirm password field */}
              <div className="relative">
                <motion.div
                  animate={{
                    scale: activeField === "confirm" ? 1.02 : 1,
                  }}
                  className="relative"
                >
                  <input
                    id="register-confirm"
                    type={showConfirm ? "text" : "password"}
                    placeholder=" "
                    value={confirm}
                    onChange={(e) => setConfirm(e.target.value)}
                    onFocus={() => setActiveField("confirm")}
                    onBlur={() => setActiveField(null)}
                    className="peer w-full rounded-xl border-2 border-white/10 bg-black/30 px-4 py-3.5 text-white placeholder-transparent focus:border-council-blue focus:outline-none focus:ring-2 focus:ring-council-blue/30 transition-all duration-300 pr-12"
                  />
                  <label htmlFor="register-confirm" className="absolute left-4 -top-2.5 px-1 text-xs font-medium text-gray-400 bg-black/30 transition-all duration-300 peer-placeholder-shown:top-3.5 peer-placeholder-shown:text-sm peer-placeholder-shown:text-gray-500 peer-focus:-top-2.5 peer-focus:text-xs peer-focus:text-council-blue">
                    Confirm Password
                  </label>
                  <button
                    type="button"
                    onClick={() => setShowConfirm(!showConfirm)}
                    className="absolute right-3 top-3.5 text-gray-500 hover:text-white transition-colors"
                  >
                    {showConfirm ? (
                      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.878 9.878L6.59 6.59m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
                      </svg>
                    ) : (
                      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
                      </svg>
                    )}
                  </button>
                </motion.div>
                
                {/* Password match indicator */}
                {confirm && (
                  <motion.div
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    className="mt-1 text-xs flex items-center gap-2"
                    aria-live="polite"
                  >
                    {password === confirm ? (
                      <span className="text-green-400 flex items-center gap-1">
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                        </svg>
                        Passwords match
                      </span>
                    ) : (
                      <span className="text-red-400 flex items-center gap-1">
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                        </svg>
                        Passwords do not match
                      </span>
                    )}
                  </motion.div>
                )}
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

              {/* Terms and conditions */}
              <div className="flex items-start gap-3 p-3 rounded-lg bg-white/5 border border-white/5">
                <div className="mt-0.5">
                  <svg className="w-5 h-5 text-council-blue" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
                  </svg>
                </div>
                <p className="text-xs text-gray-400">
                  Your data stays on your machine. We never store passwords or personal information.
                  All AI models run locally through Ollama.
                </p>
              </div>

              {/* Submit button */}
              <motion.button
                type="submit"
                disabled={isLoading || passwordStrength < 60 || password !== confirm}
                whileHover={{ scale: passwordStrength >= 60 && password === confirm ? 1.02 : 1 }}
                whileTap={{ scale: passwordStrength >= 60 && password === confirm ? 0.98 : 1 }}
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
                      Creating Council...
                    </>
                  ) : (
                    <>
                      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M18 9v3m0 0v3m0-3h3m-3 0h-3m-2-5a4 4 0 11-8 0 4 4 0 018 0zM3 20a6 6 0 0112 0v1H3v-1z" />
                      </svg>
                      Create Council Account
                    </>
                  )}
                </div>
                {!isLoading && passwordStrength >= 60 && password === confirm && (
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
                  <span className="px-2 bg-black/30 text-gray-500">Already have a council?</span>
                </div>
              </div>

              {/* Login link */}
              <motion.button
                type="button"
                onClick={() => setView("login")}
                whileHover={{ scale: 1.02 }}
                className="w-full rounded-xl border-2 border-white/10 bg-transparent py-3.5 text-white font-medium hover:border-council-blue/50 hover:bg-council-blue/5 transition-all duration-300"
              >
                <div className="flex items-center justify-center gap-2">
                  Sign In to Existing Council
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 16l-4-4m0 0l4-4m-4 4h14m-5 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h7a3 3 0 013 3v1" />
                  </svg>
                </div>
              </motion.button>
            </form>

            {/* Footer */}
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.5 }}
              className="mt-8 text-center text-xs text-gray-500 space-y-1"
            >
              <p>• All processing happens locally on your machine •</p>
              <p>• No data leaves your device • No cloud dependencies •</p>
            </motion.div>
          </div>
        </div>
      </motion.div>
    </div>
  );
}