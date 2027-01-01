"""Os testes nunca chamam o LLM local nem leem o que já foi gerado nesta máquina."""

import os
import tempfile

os.environ.setdefault("VF_ON_DEMAND_LLM", "0")
os.environ["VF_COMFY_ASSETS"] = "0"
os.environ.setdefault("VF_GENERATED_DIR", tempfile.mkdtemp(prefix="vf-generated-"))
