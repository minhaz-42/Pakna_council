"""
Vision Council Model Runner Abstraction
Supports parallel execution and streaming for LLaVA, BLIP-2, Qwen2-VL
"""
import threading

class VLMRunner:
    def __init__(self, model_name, config):
        self.model_name = model_name
        self.config = config

    def run(self, image_path, prompt, token_callback):
        if self.model_name == 'llava':
            self._run_llava(image_path, prompt, token_callback)
        # blip2 disabled: do not run or download
        # elif self.model_name == 'blip2':
        #     self._run_blip2(image_path, prompt, token_callback)
        # Qwen2-VL disabled: do not run or download
        # elif self.model_name == 'qwen2-vl':
        #     self._run_qwen2vl(image_path, prompt, token_callback)
        else:
            raise ValueError(f"Unknown model: {self.model_name}")

    def _run_llava(self, image_path, prompt, token_callback):
        import requests, base64
        url = "http://127.0.0.1:11434/api/generate"
        with open(image_path, "rb") as f:
            image_b64 = base64.b64encode(f.read()).decode("utf-8")
        data = {
            "model": "llava:7b",
            "prompt": prompt,
            "images": [image_b64],
            "stream": False
        }
        r = requests.post(url, json=data)
        r.raise_for_status()
        result = r.json()
        answer = result.get("response") or result.get("message") or str(result)
        token_callback(answer)

    # blip2 disabled: method removed to prevent accidental download

    # Qwen2-VL disabled: method removed to prevent accidental download

class VisionCouncilOrchestrator:
    def __init__(self, model_names, config):
        self.model_names = model_names
        self.config = config
        self.runners = [VLMRunner(name, config) for name in model_names]

    def run_council(self, image_path, prompt, sse_callback):
        threads = []
        results = {}
        def run_model(name, runner):
            sse_callback('model_start', {'model': name})
            def token_callback(token):
                results[name] = token
                sse_callback('model_token', {'model': name, 'token': token})
            runner.run(image_path, prompt, token_callback)
            sse_callback('model_done', {'model': name})
        for name, runner in zip(self.model_names, self.runners):
            t = threading.Thread(target=run_model, args=(name, runner))
            threads.append(t)
            t.start()
        for t in threads:
            t.join()
        for name in self.model_names:
            sse_callback('model_answer', {'model': name, 'answer': results.get(name, '')})
        return results

    def synthesize(self, model_outputs, prompt, sse_callback):
        sse_callback('synthesis_start', {})
        # TODO: Implement synthesis model call
        sse_callback('synthesis_token', {'token': '[synthesized answer]'})
        sse_callback('synthesis_done', {'answer': '[final answer]'})
        return '[final answer]'
