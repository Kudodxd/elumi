"""Keep Hugging Face downloads inside the app's models directory."""
import os

from ..translators.local import model_path


def configure_hf_cache() -> str:
    """Set the Hub cache before importing libraries that use Hugging Face Hub."""
    cache = model_path("huggingface")
    cache.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(cache)
    os.environ["HF_HUB_CACHE"] = str(cache / "hub")
    os.environ["HF_ASSETS_CACHE"] = str(cache / "assets")
    os.environ["TRANSFORMERS_CACHE"] = str(cache / "hub")
    return str(cache / "hub")
