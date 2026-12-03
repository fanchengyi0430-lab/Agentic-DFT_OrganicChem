"""Offline suite import path for the source checkout."""
from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
os.environ['AGENTDFT_NOTICE'] = 'off'  # Simulated runs and every child they start.
