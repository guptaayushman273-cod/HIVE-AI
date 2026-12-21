# Third-party components

HIVE integrates upstream components; it does not claim authorship of their models or algorithms.

| Component | Purpose | License / official source |
| --- | --- | --- |
| Qwen3-4B-GGUF | Pretrained quantized model | Apache 2.0; https://huggingface.co/Qwen/Qwen3-4B-GGUF |
| llama.cpp | CPU/NVIDIA inference server | MIT; https://github.com/ggml-org/llama.cpp |
| psutil | Hardware telemetry | BSD 3-Clause; https://github.com/giampaolo/psutil |
| Requests | HTTP transport | Apache 2.0; https://github.com/psf/requests |
| Playwright Python | Isolated browser checks using installed Chrome/Edge | Apache 2.0; https://github.com/microsoft/playwright-python |
| huggingface_hub | Pinned model downloads | Apache 2.0; https://github.com/huggingface/huggingface_hub |

Model license and card are stored in `models/`. The llama.cpp license is stored in `licenses/`. CUDA runtime redistributables retain NVIDIA's applicable terms and the notices included with their upstream packages. Transitive Python dependencies retain their own installed package metadata and licenses. No external source code has been copied into HIVE modules.
