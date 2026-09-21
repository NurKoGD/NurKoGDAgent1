import sys
from pathlib import Path

# 让测试可以直接 import backend.*
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
