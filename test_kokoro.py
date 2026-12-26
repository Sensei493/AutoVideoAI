from kokoro import KPipeline
import soundfile as sf
from pathlib import Path

pipeline = KPipeline(lang_code="f", repo_id="hexgrad/Kokoro-82M")

texte = """
Au fond des océans, dans un monde où la lumière ne parvient jamais,
se cachent des créatures que nous connaissons encore très mal.
"""

Path("output").mkdir(exist_ok=True)

for i, (_, _, audio) in enumerate(
    pipeline(texte, voice="ff_siwis", speed=0.9)
):
    sf.write(f"output/kokoro_test_{i}.wav", audio, 24000)

print("Génération terminée.")
