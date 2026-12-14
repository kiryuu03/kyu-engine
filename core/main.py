import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from rules import RULE_001

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMORY_FILE = os.path.join(BASE_DIR, "memory", "project_history.json")

with open(MEMORY_FILE, "r", encoding="utf-8") as file:
    project_memory = json.load(file)

    print("==============================")
    print("KIU EVOLUTION ENGINE")
    print("==============================")
    print("System: Online")
    print("Version: 0.3.0")
    print("Rule 001:", RULE_001)
    print("Project:", project_memory["project"])
    print("Memory: Loaded")
    print("==============================")