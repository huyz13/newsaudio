import torch
import os

# Device configuration
DEVICE = "cuda:0" if torch.cuda.is_available() else "cpu"

# Add parent directory to Python path for local TTS import
import sys
parent_dir = os.path.dirname(os.path.dirname(__file__))
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

# Model paths
MODEL_DIR = os.path.join(parent_dir, "model")
XTTS_CHECKPOINT = os.path.join(MODEL_DIR, "model.pth")
XTTS_CONFIG = os.path.join(MODEL_DIR, "config.json")
XTTS_VOCAB = os.path.join(MODEL_DIR, "vocab.json")
SPEAKER_AUDIO = os.path.join(MODEL_DIR, "vi_man.wav")

# TTS Parameters
TTS_LANGUAGE = "vi"
LENGTH_PENALTY = 1.0
REPETITION_PENALTY = 10.0
TOP_K = 10
TOP_P = 0.5

# Text processing parameters
MAX_CHUNK_LENGTH = 30  # Maximum words per chunk
MIN_FINAL_CHUNK_LENGTH = 15  # Minimum words for final chunk

print(f"TTS Device: {DEVICE}")
print(f"Model directory: {MODEL_DIR}")
print(f"Python path: {sys.path}")